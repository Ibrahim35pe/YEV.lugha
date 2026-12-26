#!/usr/bin/env python3
"""Closure batch 20 track C checks (stages 8-11 remainders).

- Stage 8 cloud: S3 multipart upload end to end against
  a local HTTP server that independently verifies every
  SigV4 signature; part failure aborts the upload.
- Stage 9 formatter: declaration-name/header comments
  stay in place, idempotent, run the output.
- Stage 9/11 test tooling: `yevc test --junit` XML
  report (pass/fail/missing-expected, refusals).
- Stage 10 regex: byte-mode UTS #18 boundary
  assertions in both byte engines + \\Z parity.
- Stage 10 kv: GETDEL / SET options / MSETNX / MGET,
  expiry-aware.
- Stages 10-11 Android: foreground-service
  background-start decision matrix.
- Stage 11 Studio: align/distribute/match-size UI
  parity (buttons + wiring served, ops over HTTP).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is
last. No new std units. Sequential by design; scratch
under target/check-tmp.
"""
import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
    src = ROOT / f".closure20-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
    finally:
        src.unlink(missing_ok=True)
    if r.returncode != 0:
        return r, {}
    r = run([str(out)], timeout=timeout, cwd=td)
    got = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            got[key] = value
    return r, got


def free_port():
    import socket
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------------- formatter ----------------

FMT_SRC = """\
struct P /* sp */ { x: Int }
struct Q<T /* qt */> { v: T }
enum E /* ee */ { A, B }
trait Tr /* tt */ { fn m /* mm */ (a: Int) -> Int; type X /* xx */; }
impl P /* ip */ { fn get(self: &Self) -> Int { return self.x; } }
class C /* cc */ { value: Int, }
actor Ac /* aa */ { count: Int, }
type Alias /* al */ = Int;
macro twice /* tw */ (v) => v + v;
fn f /* ff */ (a: Int) -> Int { return a; }
fn g /* gg */ <T>(v: T) -> T { return v; }
fn main() -> Int { println(f(1) + twice!(2) + g(3)); return 0; }
"""


def check_fmt(td):
    src = Path(td) / "fmt20.yev"
    src.write_text(FMT_SRC)
    r = run([str(YEVC), "fmt", str(src)])
    once = r.stdout
    for want in [
            "struct P /* sp */ {",
            "struct Q<T /* qt */> {",
            "enum E /* ee */ {",
            "trait Tr /* tt */ {",
            "fn m /* mm */(a: Int) -> Int;",
            "type X /* xx */;",
            "impl P /* ip */ {",
            "class C /* cc */ {",
            "actor Ac /* aa */ {",
            "type Alias /* al */ = Int;",
            "macro twice /* tw */(v) => v + v;",
            "fn f /* ff */(a: Int) -> Int {",
            "fn g /* gg */<T>(v: T) -> T {"]:
        check(f"fmt decl comment {want[:28]}",
              want in once, once + r.stderr)
    src.write_text(once)
    r2 = run([str(YEVC), "fmt", str(src)])
    check("fmt idempotent", r2.stdout == once, r2.stdout)
    r3 = run([str(YEVC), "run", str(src)], timeout=300)
    check("fmt output runs", r3.returncode == 0
          and r3.stdout.strip() == "8",
          f"rc={r3.returncode} out={r3.stdout} err={r3.stderr}")


# ---------------- junit ----------------

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def check_junit(td):
    proj = Path(td) / "proj"
    write(proj / "src/main.yev",
          "fn main() -> Int { println(1); return 0; }\n"
          "fn test_ok() -> Bool { return true; }\n"
          "fn test_bad() -> Bool { return false; }\n")
    write(proj / "tests/prog.yev",
          "fn main() -> Int { println(\"hi\"); return 0; }\n")
    write(proj / "tests/prog.expected", "hi\n")
    write(proj / "tests/orphan.yev",
          "fn main() -> Int { println(2); return 0; }\n")
    report = Path(td) / "report.xml"
    r = run([str(YEVC), "test", str(proj),
             "--junit", str(report)])
    check("junit run still reports 2/4",
          r.returncode == 1 and "2/4 tests passed" in r.stdout,
          r.stdout + r.stderr)
    root = ET.parse(report).getroot()
    suite = root.find("testsuite")
    cases = {c.get("name"): c for c in suite.findall("testcase")}
    check("junit counts",
          root.get("tests") == "4"
          and root.get("failures") == "2"
          and suite.get("tests") == "4",
          ET.tostring(root).decode()[:400])
    check("junit pass cases have no failure",
          cases["test_ok"].find("failure") is None
          and cases["prog.yev"].find("failure") is None,
          ET.tostring(root).decode()[:400])
    check("junit failure messages",
          cases["test_bad"].find("failure") is not None
          and "missing .expected"
          in cases["orphan.yev"].find("failure").get("message"),
          ET.tostring(root).decode()[:600])
    check("junit classname is the test file",
          cases["test_ok"].get("classname").endswith("src/main.yev")
          and cases["prog.yev"].get("classname")
          .endswith("tests/prog.yev"),
          ET.tostring(root).decode()[:400])
    r = run([str(YEVC), "test", str(proj), "--list",
             "--junit", str(report)])
    check("junit with --list refused", r.returncode != 0,
          r.stdout + r.stderr)
    r = run([str(YEVC), "test", str(proj), "--junit",
             str(Path(td) / "nope" / "report.xml")])
    check("junit unwritable report is exit 2",
          r.returncode == 2 and "JUnit" in r.stderr,
          f"rc={r.returncode} {r.stdout} {r.stderr}")
    empty = Path(td) / "empty"
    write(empty / "src/main.yev",
          "fn main() -> Int { return 0; }\n")
    report2 = Path(td) / "empty.xml"
    r = run([str(YEVC), "test", str(empty),
             "--junit", str(report2)])
    root2 = ET.parse(report2).getroot()
    check("junit no-tests writes empty report",
          r.returncode == 1 and root2.get("tests") == "0",
          f"rc={r.returncode} {r.stdout} {r.stderr}")


# ---------------- cloud multipart ----------------

SECRET = "sk-test"
ACCESS = "ak-test"
REGION = "eu-central-1"


def sigv4_ok(handler, body):
    auth = handler.headers.get("Authorization", "")
    if not auth.startswith("AWS4-HMAC-SHA256 "):
        return False
    fields = {}
    for part in auth[len("AWS4-HMAC-SHA256 "):].split(", "):
        key, _, value = part.partition("=")
        fields[key] = value
    signed = fields.get("SignedHeaders", "").split(";")
    parsed = urllib.parse.urlsplit(handler.path)
    query_pairs = urllib.parse.parse_qsl(
        parsed.query, keep_blank_values=True)
    canonical_query = "&".join(
        f"{urllib.parse.quote(k, safe='-_.~')}="
        f"{urllib.parse.quote(v, safe='-_.~')}"
        for k, v in sorted(query_pairs))
    canonical_headers = ""
    for name in signed:
        value = handler.headers.get(name, "")
        canonical_headers += f"{name}:{value.strip()}\n"
    canonical = "\n".join([
        handler.command, parsed.path, canonical_query,
        canonical_headers, ";".join(signed),
        hashlib.sha256(body).hexdigest()])
    amz_date = handler.headers.get("x-amz-date", "")
    scope = f"{amz_date[:8]}/{REGION}/s3/aws4_request"
    if fields.get("Credential") != f"{ACCESS}/{scope}":
        return False
    to_sign = "\n".join([
        "AWS4-HMAC-SHA256", amz_date, scope,
        hashlib.sha256(canonical.encode()).hexdigest()])
    key = ("AWS4" + SECRET).encode()
    for part in [amz_date[:8], REGION, "s3", "aws4_request"]:
        key = hmac.new(key, part.encode(),
                       hashlib.sha256).digest()
    expected = hmac.new(key, to_sign.encode(),
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected,
                               fields.get("Signature", ""))


class S3Handler(BaseHTTPRequestHandler):
    requests = []
    fail_part2 = False

    def log_message(self, *args):
        pass

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        parsed = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(
            parsed.query, keep_blank_values=True))
        S3Handler.requests.append({
            "method": self.command, "path": parsed.path,
            "query": query, "body": body,
            "sig_ok": sigv4_ok(self, body)})
        if self.command == "POST" and "uploads" in query:
            payload = (b"<InitiateMultipartUploadResult>"
                       b"<UploadId>up&amp;1</UploadId>"
                       b"</InitiateMultipartUploadResult>")
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif self.command == "PUT" and "partNumber" in query:
            part = query["partNumber"]
            if S3Handler.fail_part2 and part == "2":
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("ETag", f'"etag{part}"')
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.command == "POST" and "uploadId" in query:
            payload = (b"<CompleteMultipartUploadResult>"
                       b"<ETag>\"final\"</ETag>"
                       b"</CompleteMultipartUploadResult>")
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif self.command == "DELETE":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_response(400)
            self.send_header("Content-Length", "0")
            self.end_headers()

    do_POST = _handle
    do_PUT = _handle
    do_DELETE = _handle


CLOUD_CLIENT = r"""
import "std/cloud.yev";
fn main() -> Int {
    var data = "x";
    while data.len() < 5242883 {
        data += data;
    }
    data = data.slice(0, 5242883);
    var client = cloud_client_new(&"127.0.0.1", __PORT__);
    cloud_configure(&mut client, &"", &"", 0, 10);
    let creds = CloudS3Credentials {
        access_key: "ak-test", secret_key: "sk-test",
        region: "eu-central-1"
    };
    let result = cloud_s3_multipart_upload(
        &mut client, &creds, &"/bucket/key", &data,
        5242880, &"20261226T120000Z", &"20261226");
    println("ok=" + to_string(result.ok));
    println("upload_id=" + result.upload_id);
    println("parts=" + to_string(result.parts));
    println("etags=" + to_string(result.etags.len()));
    if result.etags.len() == 2 {
        println("etag1=" + result.etags[0]);
        println("etag2=" + result.etags[1]);
    }
    println("error=" + result.error);
    return 0;
}
"""


def check_cloud(td):
    server = ThreadingHTTPServer(("127.0.0.1", 0), S3Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever,
                              daemon=True)
    thread.start()
    try:
        S3Handler.requests = []
        S3Handler.fail_part2 = False
        r, got = build_and_run(
            CLOUD_CLIENT.replace("__PORT__", str(port)),
            td, "cloud20")
        reqs = S3Handler.requests
        check("cloud multipart ok",
              got.get("ok") == "true"
              and got.get("upload_id") == "up&1"
              and got.get("parts") == "2"
              and got.get("etag1") == '"etag1"',
              f"{got} {r.stdout} {r.stderr}")
        check("cloud multipart request sequence",
              [(q["method"], sorted(q["query"]))
               for q in reqs] == [
                  ("POST", ["uploads"]),
                  ("PUT", ["partNumber", "uploadId"]),
                  ("PUT", ["partNumber", "uploadId"]),
                  ("POST", ["uploadId"])],
              str([(q["method"], q["query"]) for q in reqs]))
        check("cloud multipart SigV4 verified by server",
              len(reqs) == 4 and all(q["sig_ok"] for q in reqs),
              str([q["sig_ok"] for q in reqs]))
        check("cloud multipart part sizes",
              len(reqs) == 4
              and len(reqs[1]["body"]) == 5242880
              and len(reqs[2]["body"]) == 3
              and reqs[1]["body"] == b"x" * 5242880,
              str([len(q["body"]) for q in reqs]))
        complete = reqs[3]["body"].decode() if len(reqs) == 4 else ""
        check("cloud multipart complete XML",
              "<PartNumber>1</PartNumber>" in complete
              and "&quot;etag1&quot;" in complete
              and "<PartNumber>2</PartNumber>" in complete
              and "&quot;etag2&quot;" in complete,
              complete)
        # Part failure: abort is sent, error names it.
        S3Handler.requests = []
        S3Handler.fail_part2 = True
        r, got = build_and_run(
            CLOUD_CLIENT.replace("__PORT__", str(port)),
            td, "cloud20fail")
        reqs = S3Handler.requests
        check("cloud multipart part failure aborts",
              got.get("ok") == "false"
              and "upload part 2 failed" in got.get("error", "")
              and "upload aborted" in got.get("error", "")
              and [q["method"] for q in reqs]
              == ["POST", "PUT", "PUT", "DELETE"],
              f"{got} {[q['method'] for q in reqs]}")
    finally:
        server.shutdown()


# ---------------- probe: kv/android/regex_bytes ----------------

PROBE = r"""
import "std/kv.yev";
import "std/android_decisions.yev";
import "std/regex_bytes.yev";
import "std/cloud.yev";

fn show(value: &Option<String>) -> String {
    match value {
        Some(found) => {
            return found.slice(0, found.len());
        },
        None => { return "none"; }
    };
}
fn span(pattern: &String, text: &String) -> String {
    let re = rb_compile(pattern);
    if !re.ok { return "bad"; }
    let hit = rb_search(&re, text);
    if !hit.found { return "none"; }
    return to_string(hit.start) + "," + to_string(hit.end);
}
fn main() -> Int {
    let path = "probe20.kv";
    remove_file(&path);
    // SET options + expiry + GETDEL.
    var r = kv_set_options_at(&path, &"k", &"v1",
        &"nx", 1000, false, true, 10000);
    println("nx=" + to_string(r.ok) + ","
        + to_string(r.applied) + "," + show(&r.old));
    r = kv_set_options_at(&path, &"k", &"v2",
        &"nx", 0, false, true, 10000);
    println("nx-live=" + to_string(r.applied) + ","
        + show(&r.old));
    r = kv_set_options_at(&path, &"k", &"v2",
        &"xx", 0, true, true, 10000);
    println("xx-keepttl=" + to_string(r.applied)
        + "," + show(&r.old) + ","
        + show(&kv_get_at(&path, &"k", 10500)) + ","
        + show(&kv_get_at(&path, &"k", 11001)));
    r = kv_set_options_at(&path, &"k", &"v3",
        &"xx", 0, false, true, 11001);
    println("xx-expired=" + to_string(r.applied)
        + "," + show(&r.old));
    r = kv_set_options_at(&path, &"k", &"v3",
        &"nx", 0, false, false, 11001);
    println("nx-expired=" + to_string(r.applied));
    println("getdel=" + show(
        &kv_get_del_at(&path, &"k", 11001)));
    println("getdel-gone=" + show(
        &kv_get_del_at(&path, &"k", 11001)));
    r = kv_set_options_at(&path, &"k", &"v",
        &"bogus", 0, false, false, 11001);
    println("bad-condition=" + to_string(r.ok));
    r = kv_set_options_at(&path, &"k", &"v",
        &"", 100, true, false, 11001);
    println("keepttl-conflict=" + to_string(r.ok));
    r = kv_set_options_at(&path, &"k", &"v",
        &"", 0 - 5, false, false, 11001);
    println("bad-ttl=" + to_string(r.ok));
    // MSETNX atomicity + MGET.
    var pairs: List<KvPair> = [];
    pairs.push(KvPair { key: "a", value: "1" });
    pairs.push(KvPair { key: "b", value: "2" });
    println("msetnx=" + to_string(
        kv_mset_nx_at(&path, &pairs, 11001)));
    var pairs2: List<KvPair> = [];
    pairs2.push(KvPair { key: "c", value: "3" });
    pairs2.push(KvPair { key: "a", value: "9" });
    println("msetnx-blocked=" + to_string(
        kv_mset_nx_at(&path, &pairs2, 11001)) + ","
        + show(&kv_get_at(&path, &"c", 11001)) + ","
        + show(&kv_get_at(&path, &"a", 11001)));
    var dup: List<KvPair> = [];
    dup.push(KvPair { key: "d", value: "1" });
    dup.push(KvPair { key: "d", value: "2" });
    println("msetnx-dup=" + to_string(
        kv_mset_nx_at(&path, &dup, 11001)));
    var keys: List<String> = ["a", "missing", "b"];
    let values = kv_mget_at(&path, &keys, 11001);
    println("mget=" + show(&values[0]) + ","
        + show(&values[1]) + "," + show(&values[2]));
    remove_file(&path);

    // Android FGS background-start matrix.
    println("fgs-pre26=" + to_string(
        and11_fgs_start_decide(25, false, &"",
            &"dataSync").action));
    println("fgs-28-bg=" + to_string(
        and11_fgs_start_decide(28, false, &"",
            &"dataSync").action) + "," + to_string(
        and11_fgs_start_decide(28, false, &"",
            &"dataSync").start_foreground_within_ms));
    println("fgs-31-bg=" + to_string(
        and11_fgs_start_decide(31, false, &"",
            &"dataSync").action));
    println("fgs-31-visible=" + to_string(
        and11_fgs_start_decide(31, true, &"",
            &"dataSync").action));
    println("fgs-31-alarm=" + to_string(
        and11_fgs_start_decide(31, false,
            &"exact_alarm", &"dataSync").action));
    println("fgs-31-fcm=" + to_string(
        and11_fgs_start_decide(31, false,
            &"high_priority_fcm", &"dataSync").action));
    println("fgs-boot34=" + to_string(
        and11_fgs_start_decide(34, false,
            &"boot_completed", &"camera").action));
    println("fgs-boot35-camera=" + to_string(
        and11_fgs_start_decide(35, false,
            &"boot_completed", &"camera").action));
    println("fgs-boot35-location=" + to_string(
        and11_fgs_start_decide(35, false,
            &"boot_completed", &"location").action));
    println("fgs-unknown=" + to_string(
        and11_fgs_start_decide(31, false,
            &"whenever", &"dataSync").action));

    // Byte-mode boundary assertions.
    println("rb-start-end=" + span(
        &"\\b{start}cat\\b{end}", &"a cat here"));
    println("rb-start-miss=" + span(
        &"\\b{start}cat", &"concatenate"));
    println("rb-end-miss=" + span(
        &"cat\\b{end}", &"cats"));
    println("rb-start-half=" + span(
        &"\\b{start-half}cat", &"x cat"));
    println("rb-end-half=" + span(
        &"cat\\b{end-half}", &"cat!"));
    println("rb-bad-name=" + span(
        &"\\b{nope}cat", &"cat"));
    println("rb-z=" + span(&"cat\\Z", &"cat"));
    println("rb-z-miss=" + span(&"cat\\Z", &"cat\n"));

    // Multipart validation refusals (no request made).
    var client = cloud_client_new(&"127.0.0.1", 9);
    let creds = CloudS3Credentials {
        access_key: "ak", secret_key: "sk",
        region: "eu-central-1"
    };
    println("mp-empty=" + cloud_s3_multipart_upload(
        &mut client, &creds, &"/b/k", &"", 5242880,
        &"20261226T120000Z", &"20261226").error);
    println("mp-small-part=" + cloud_s3_multipart_upload(
        &mut client, &creds, &"/b/k", &"small", 2,
        &"20261226T120000Z", &"20261226").error);
    println("mp-bad-date=" + cloud_s3_multipart_upload(
        &mut client, &creds, &"/b/k", &"small",
        5242880, &"20261226T120000Z",
        &"20261227").error);
    println("xml-escape=" + cloud_xml_escape(
        &"a<&>\"'"));
    return 0;
}
"""

PROBE11 = r"""
import "std/regex_closure11.yev";
fn span(pattern: &String, text: &String) -> String {
    let re = regex11_compile(pattern);
    if !re.ok { return "bad"; }
    let hit = regex11_search(&re, text);
    return to_string(hit.0) + "," + to_string(hit.1);
}
fn main() -> Int {
    println("disp-start-end=" + span(
        &"(?-u)\\b{start}cat\\b{end}", &"a cat here"));
    println("disp-miss=" + span(
        &"(?-u)\\b{start}cat", &"concatenate"));
    println("disp-bad=" + span(
        &"(?-u)\\b{nope}cat", &"cat"));
    println("disp-z=" + span(&"(?-u)cat\\Z", &"cat"));
    return 0;
}
"""

EXPECTED = {
    "nx": "true,true,none",
    "nx-live": "false,v1",
    "xx-keepttl": "true,v1,v2,none",
    "xx-expired": "false,none",
    "nx-expired": "true",
    "getdel": "v3",
    "getdel-gone": "none",
    "bad-condition": "false",
    "keepttl-conflict": "false",
    "bad-ttl": "false",
    "msetnx": "true",
    "msetnx-blocked": "false,none,1",
    "msetnx-dup": "false",
    "mget": "1,none,2",
    "fgs-pre26": "0",
    "fgs-28-bg": "0,5000",
    "fgs-31-bg": "1",
    "fgs-31-visible": "0",
    "fgs-31-alarm": "0",
    "fgs-31-fcm": "0",
    "fgs-boot34": "0",
    "fgs-boot35-camera": "1",
    "fgs-boot35-location": "0",
    "fgs-unknown": "2",
    "rb-start-end": "2,5",
    "rb-start-miss": "none",
    "rb-end-miss": "none",
    "rb-start-half": "2,5",
    "rb-end-half": "0,3",
    "rb-bad-name": "bad",
    "rb-z": "0,3",
    "rb-z-miss": "none",
    "mp-empty": "empty data: use a single PUT, not multipart",
    "mp-small-part": "part size under the 5 MiB S3 minimum",
    "mp-bad-date": "amz_date/date_stamp malformed or mismatched",
    "xml-escape": "a&lt;&amp;&gt;&quot;&apos;",
    "disp-start-end": "2,5",
    "disp-miss": "-1,-1",
    "disp-bad": "bad",
    "disp-z": "0,3",
}


def check_probe(td):
    for source, name in [(PROBE, "probe20"),
                         (PROBE11, "probe20b")]:
        r, got = build_and_run(source, td, name)
        for key, want in EXPECTED.items():
            if key in got or name == "probe20":
                if key.startswith("disp-") != (name == "probe20b"):
                    continue
                check(f"probe {key}", got.get(key) == want,
                      f"got {got.get(key)!r} want {want!r} "
                      f"{r.stdout} {r.stderr}")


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
        for button in ["designer-align-right",
                       "designer-align-bottom",
                       "designer-align-center-x",
                       "designer-align-center-y",
                       "designer-distribute-x",
                       "designer-distribute-y",
                       "designer-match-size"]:
            check(f"studio UI {button} served",
                  button in html)
        check("studio UI align/distribute wiring",
              'alignSiblings("right")' in html
              and 'alignSiblings("center_y")' in html
              and 'distributeSiblings("x")' in html
              and 'op: "distribute"' in html
              and 'op: "match_size"' in html)
        check("studio match-size handler not spliced "
              "inside designOp",
              html.count('getElementById("designer-match-size")')
              == 1
              and html.index('getElementById("designer-match-size")')
              > html.index("function renderDesign"),
              "handler placement")
        session = None

        def op(payload):
            nonlocal session
            status, data = post("/api/designer",
                                {"session": session,
                                 "op": payload})
            if status == 200:
                session = data["session"]
            return status, data

        for name, x, y, w, h in [("a", 0, 0, 80, 30),
                                  ("b", 100, 50, 50, 20),
                                  ("c", 200, 10, 40, 10)]:
            op({"op": "add", "widget": {
                "kind": "label", "name": name, "x": x,
                "y": y, "w": w, "h": h}})
        status, data = op({"op": "align",
                           "names": ["a", "b", "c"],
                           "edge": "right"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio align right",
              status == 200
              and all(preview[n]["x"] + preview[n]["w"] == 240
                      for n in "abc"),
              json.dumps(data.get("preview"))[:400])
        status, data = op({"op": "align",
                           "names": ["a", "b", "c"],
                           "edge": "center_y"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio align center_y",
              status == 200
              and len({preview[n]["y"] + preview[n]["h"] // 2
                       for n in "abc"}) == 1,
              json.dumps(data.get("preview"))[:400])
        status, data = op({"op": "distribute",
                           "names": ["a", "b", "c"],
                           "axis": "x"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        gaps = [preview["b"]["x"] - (preview["a"]["x"]
                                     + preview["a"]["w"]),
                preview["c"]["x"] - (preview["b"]["x"]
                                     + preview["b"]["w"])]
        check("studio distribute x equal gaps",
              status == 200 and abs(gaps[0] - gaps[1]) <= 1,
              f"{gaps} {json.dumps(data.get('preview'))[:300]}")
        status, _ = op({"op": "distribute",
                        "names": ["a", "b"], "axis": "x"})
        check("studio distribute two refused",
              status == 400, str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()


def check_example(td):
    r = run([str(YEVC), "run",
             str(ROOT / "examples" / "closure20_c.yev")],
            timeout=300, cwd=td)
    check("example closure20_c runs",
          r.returncode == 0
          and "getdel=selam" in r.stdout
          and "rb-boundary=2,5" in r.stdout
          and "fgs-boot35=1" in r.stdout,
          f"rc={r.returncode} {r.stdout} {r.stderr}")


def main():
    scratch = ROOT / "target" / "check-tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as td:
        check_fmt(td)
        check_junit(td)
        check_cloud(td)
        check_probe(td)
        check_studio(td)
        check_example(td)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
