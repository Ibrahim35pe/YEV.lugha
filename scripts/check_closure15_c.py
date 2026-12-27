#!/usr/bin/env python3
"""Closure batch 15 track C checks (stages 8-11 remainders).

- Stage 8 debugger: multithreaded event stream is serialized
  (spawned threads calling wrapped functions: no interleaved
  markers, no stdin race, program completes with the right
  result under trace and debug), and remote debugging is DAP
  over loopback TCP (`yevc dap --listen 127.0.0.1:0`), with a
  non-loopback bind refused by name.
- Stage 9 formatter canonicalizations: if let / while let /
  guard let / let-else / interpolation / interface / postfix
  async / defer-expr print as written, idempotently, and the
  formatted program runs identically; an untyped lambda's
  last-parameter comment stays inside the pipes.
- Stage 9 package Studio lockfile UI: /api/packages parses a
  real yev.lock v2 (multi-version name, sha256/signer pins,
  workspace member) merged with manifest kinds, over HTTP
  against the real Studio binary.
- Stages 10-11 regex: every binary property in PropList +
  DerivedCoreProperties (UCD 15.1) resolves in \\p{...},
  verified against the UCD files when present (sampled
  codepoints per property, positive and negative), plus
  aliases, \\p{Prop=true/false}, ASCII and Assigned.
- Stages 10-11 sort NaN sign: float_bits/float_from_bits
  round-trip, totalOrder places -NaN below -inf and orders
  NaN payloads, sort_floats_total orders a mixed list,
  copysign sees the NaN sign; reference is Python struct.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is last.
"""
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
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


def run(cmd, timeout=300, stdin=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, input=stdin)


def build_and_run(source, td, name, timeout=300):
    src = ROOT / f".closure15-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        if r.returncode != 0:
            return r, {}
        r = run([str(out)], timeout=timeout)
    finally:
        src.unlink(missing_ok=True)
    got = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            got[key] = value
    return r, got


# ---------------- formatter ----------------

FMT_SRC = """\
interface Shape { fn area(self: &Self) -> Int; }
fn work(n: Int) async -> Int { return n; }
fn apply(f: fn(Int) -> Int, v: Int) -> Int { return f(v); }
fn main() -> Int {
    let a: Option<Int> = Option::Some(3);
    var total = 0;
    if let Some(v) = a { total = total + v; }
    var cur: Option<Int> = Option::Some(2);
    while let Some(v) = cur && v > 0 { total = total + v; cur = Option::None; }
    guard let g = a else { return 1; };
    var Some(w) = a else { return 2; };
    defer println("bye");
    println(f"total={total + g + w + apply(|x /* ex */| { return x + 1; }, 1) + apply(|y /* why */| y + 2, 2)}");
    return 0;
}
"""


def check_fmt(td):
    src = Path(td) / "fmt.yev"
    src.write_text(FMT_SRC)
    r = run([str(YEVC), "fmt", str(src)], timeout=60)
    once = r.stdout
    kept = ["interface Shape", "fn work(n: Int) async -> Int",
            "if let Some(v) = a", "while let Some(v) = cur && v > 0",
            "guard let g = a else", "var Some(w) = a else",
            'defer println("bye");', "|x /* ex */|", "|y /* why */|",
            'f"total={total + g + w + apply(']
    missing = [k for k in kept if k not in once]
    check("fmt canonicalizations preserved as written",
          r.returncode == 0 and not missing,
          f"missing={missing} out={once!r} err={r.stderr}")
    src2 = Path(td) / "fmt2.yev"
    src2.write_text(once)
    r2 = run([str(YEVC), "fmt", str(src2)], timeout=60)
    check("fmt idempotent", r2.stdout == once)
    r3 = run([str(YEVC), "run", str(src2)], timeout=180)
    check("fmt output runs identically",
          r3.returncode == 0
          and r3.stdout == "total=17\nbye\n",
          f"rc={r3.returncode} out={r3.stdout!r} err={r3.stderr}")


# ---------------- debugger ----------------

MT_SRC = """\
fn work(n: Int) -> Int {
    var total = 0;
    var i = 0;
    while i < n {
        total = total + i;
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    let a = spawn(|| -> Int { return work(50); });
    let b = spawn(|| -> Int { return work(60); });
    let c = spawn(|| -> Int { return work(70); });
    println(work(10) + a.join() + b.join() + c.join());
    return 0;
}
"""
MT_RESULT = str(45 + 1225 + 1770 + 2415)


def check_debugger(td):
    src = Path(td) / "mt.yev"
    src.write_text(MT_SRC)
    r = run([str(YEVC), "trace", str(src)], timeout=180)
    check("mt trace completes with right result",
          r.returncode == 0 and f"\n  {MT_RESULT}\n" in r.stdout
          or MT_RESULT in r.stdout,
          f"rc={r.returncode} out={r.stdout[-500:]} err={r.stderr}")
    check("mt trace markers never interleave",
          "@@YEV" not in r.stdout
          and r.stdout.count("work(n=") == 4
          and r.stdout.count("< work =") == 4,
          r.stdout)
    r = run([str(YEVC), "debug", str(src), "--break", "work"],
            timeout=180, stdin="continue\n" * 8)
    check("mt debug completes with right result",
          r.returncode == 0 and MT_RESULT in r.stdout
          and "program exited ok" in r.stdout,
          f"rc={r.returncode} out={r.stdout[-800:]} err={r.stderr}")
    check("mt debug markers never leak/interleave",
          "@@YEV" not in r.stdout, r.stdout)
    # Non-loopback remote bind refused by name, before building.
    r = run([str(YEVC), "dap", str(src), "--listen", "0.0.0.0:4711"],
            timeout=60)
    check("dap non-loopback listen refused",
          r.returncode != 0 and "loopback only" in r.stderr,
          f"rc={r.returncode} err={r.stderr}")
    check_dap_listen(src)


def dap_send(sock, seq, command, arguments=None):
    body = json.dumps({"seq": seq, "type": "request",
                       "command": command,
                       "arguments": arguments or {}}).encode()
    sock.sendall(b"Content-Length: %d\r\n\r\n" % len(body) + body)


def dap_read(sock, buf):
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("dap socket closed")
        buf += chunk
    head, buf = buf.split(b"\r\n\r\n", 1)
    length = int(head.split(b":")[1].strip())
    while len(buf) < length:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("dap socket closed")
        buf += chunk
    return json.loads(buf[:length]), buf[length:]


def check_dap_listen(src):
    proc = subprocess.Popen(
        [str(YEVC), "dap", str(src), "--listen", "127.0.0.1:0"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = proc.stderr.readline()
        check("dap listen announces loopback port",
              "listening on 127.0.0.1:" in line, line)
        port = int(line.split("127.0.0.1:")[1].split()[0])
        sock = socket.create_connection(("127.0.0.1", port), timeout=30)
        buf = b""
        seq = 0
        events = []

        def request(command, arguments=None):
            nonlocal buf, seq
            seq += 1
            dap_send(sock, seq, command, arguments)
            while True:
                msg, buf = dap_read(sock, buf)
                if msg.get("type") == "event":
                    events.append(msg)
                    continue
                return msg

        resp = request("initialize", {"adapterID": "yev"})
        check("dap remote initialize", resp.get("success") is True,
              str(resp))
        resp = request("launch", {"program": str(src)})
        check("dap remote launch", resp.get("success") is True,
              str(resp))
        resp = request("setBreakpoints", {
            "source": {"path": str(src)},
            "breakpoints": [{"line": 2}]})
        check("dap remote setBreakpoints",
              resp.get("success") is True, str(resp))
        resp = request("configurationDone")
        check("dap remote configurationDone",
              resp.get("success") is True, str(resp))
        # Collect until stopped (breakpoint) or terminated.
        stopped = any(e.get("event") == "stopped" for e in events)
        deadline = time.time() + 60
        while not stopped and time.time() < deadline:
            sock.settimeout(5)
            try:
                msg, buf = dap_read(sock, buf)
            except (socket.timeout, TimeoutError):
                break
            if msg.get("type") == "event":
                events.append(msg)
                stopped = msg.get("event") == "stopped"
        check("dap remote stopped at breakpoint", stopped,
              str(events)[:500])
        resp = request("threads")
        # Closure27-e: thread ids are OS thread ids; the
        # first is main and spawned threads are listed too.
        threads = resp.get("body", {}).get("threads", [])
        check("dap remote threads",
              resp.get("success") is True
              and len(threads) >= 2
              and threads[0]["name"] == "main"
              and threads[0]["id"] > 1
              and all(t["id"] > 1 for t in threads), str(resp))
        # Continue until terminated (breakpoint may hit again
        # on other threads; keep continuing).
        terminated = False
        for _ in range(20):
            request("continue", {"threadId": 1})
            deadline = time.time() + 30
            while time.time() < deadline:
                sock.settimeout(5)
                try:
                    msg, buf = dap_read(sock, buf)
                except (socket.timeout, TimeoutError):
                    break
                if msg.get("type") == "event":
                    events.append(msg)
                    if msg.get("event") == "terminated":
                        terminated = True
                        break
                    if msg.get("event") == "stopped":
                        break
            if terminated:
                break
        check("dap remote program terminated", terminated,
              str(events)[-500:])
        output = "".join(
            e["body"].get("output", "") for e in events
            if e.get("event") == "output")
        check("dap remote program output", MT_RESULT in output,
              output)
        request("disconnect")
        sock.close()
        proc.wait(timeout=30)
        check("dap remote adapter exits clean",
              proc.returncode == 0, str(proc.returncode))
    finally:
        if proc.poll() is None:
            proc.kill()


# ---------------- Studio lockfile UI ----------------

def check_studio():
    if not STUDIO.exists():
        check("studio binary present", False, str(STUDIO))
        return
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    proc = subprocess.Popen(
        [str(STUDIO), "serve", "--port", str(port),
         "--yevc", str(YEVC)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        def post(path, payload):
            request = urllib.request.Request(
                base + path, data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST")
            try:
                with urllib.request.urlopen(request, timeout=30) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")

        for _ in range(100):
            try:
                with urllib.request.urlopen(base + "/api/health",
                                            timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        with urllib.request.urlopen(base + "/", timeout=5) as r:
            html = r.read().decode()
        check("studio UI detects real lockfile",
              "lock-version" in html and "sha256:" in html)
        manifest = ('[package]\nname = "app"\n\n[dependencies]\n'
                    'core = "^1.0.0"\n\n[dev-dependencies]\n'
                    'testkit = "^2.0.0"\n')
        lock = ('# yev.lock - generated by yevc\n'
                'lock-version = "2"\nname = "app"\n'
                'version = "0.1.0"\nmember = "app 0.1.0"\n'
                'dependency = "core 1.2.0 aaaa"\n'
                'dependency-sha256 = "core@1.2.0 deadbeefcafe"\n'
                'dependency-signer = "core@1.2.0 signerkey"\n'
                'dependency = "core 2.0.0 bbbb"\n'
                'dependency-sha256 = "core@2.0.0 feedface"\n'
                'dependency = "util 0.3.0 cccc"\n'
                'dependency-sha256 = "util 0123456789"\n')
        status, data = post("/api/packages",
                            {"manifest": manifest, "lock": lock})
        rows = {(r["name"], r["version"]): r
                for r in data.get("packages", [])}
        check("studio packages real lockfile rows",
              status == 200 and len(rows) == 5, json.dumps(data))
        core1 = rows.get(("core", "1.2.0"), {})
        core2 = rows.get(("core", "2.0.0"), {})
        check("studio multi-version pins kept apart",
              core1.get("checksum") == "deadbeefcafe"
              and core1.get("signer") == "signerkey"
              and core2.get("checksum") == "feedface",
              json.dumps(data))
        check("studio kinds direct/transitive/member/dev",
              core1.get("kind") == "direct"
              and rows.get(("util", "0.3.0"), {}).get("kind")
              == "transitive"
              and rows.get(("app", "0.1.0"), {}).get("kind")
              == "member"
              and rows.get(("testkit", "^2.0.0"), {}).get("locked")
              is False,
              json.dumps(data))
        status, data = post("/api/packages", {"lock": "hello\n"})
        check("studio garbage lock is a diagnostic",
              status == 200 and data.get("diagnostics"),
              json.dumps(data))
    finally:
        proc.kill()


# ---------------- regex binary properties + sort ----------------

def ucd_properties():
    props = {}
    for name in ("PropList.txt", "DerivedCoreProperties.txt"):
        path = Path("/usr/share/unicode") / name
        if not path.exists():
            return None
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.split("#")[0].strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(";")]
            rng, value = parts[0], parts[1]
            if value == "InCB":
                continue
            lo, _, hi = rng.partition("..")
            props.setdefault(value, []).append(
                (int(lo, 16), int(hi or lo, 16)))
    return props


PROBE = r'''
import "std/regex.yev";
import "std/sort.yev";
import "std/math.yev";
import "std/collections.yev";
fn hit(pattern: &String, text: &String) -> String {
    match regex_compile(pattern) {
        Some(re) => {
            match regex_search(&re, text) {
                Some(m) => { return "1"; },
                None => { return "0"; }
            };
        },
        None => { return "X"; }
    };
    return "?";
}
fn chr(cp: Int) -> String {
    return char_string(cp);
}
fn main() -> Int {
__CASES__
    // Sort NaN sign / totalOrder.
    let pos_nan = float_from_bits(9221120237041090560);
    let neg_nan = float_from_bits(0 - 2251799813685248);
    let neg_nan_big = float_from_bits(0 - 1);
    let pos_inf = 1.0 / 0.0;
    let neg_inf = 0.0 - pos_inf;
    println("bits_pos=" + to_string(float_bits(pos_nan)));
    println("bits_neg_sign=" + to_string(float_bits(neg_nan) < 0));
    println("roundtrip=" + to_string(
        float_bits(float_from_bits(4607182418800017408))));
    println("neg_nan_lt_neg_inf=" + to_string(
        sort_float_total_compare(neg_nan, neg_inf)));
    println("pos_nan_gt_pos_inf=" + to_string(
        sort_float_total_compare(pos_nan, pos_inf)));
    println("neg_nan_payload=" + to_string(
        sort_float_total_compare(neg_nan_big, neg_nan)));
    println("neg_zero=" + to_string(sort_float_total_compare(
        float_from_bits(0 - 9223372036854775807 - 1), 0.0)));
    var collections_less = false;
    match compare_floats_total(&neg_nan, &neg_inf) {
        Less => { collections_less = true; },
        Equal => { },
        Greater => { }
    };
    println("collections_neg_nan=" + to_string(collections_less));
    println("copysign_neg_nan=" + to_string(
        copysign_float(1.0, neg_nan)));
    println("copysign_pos_nan=" + to_string(
        copysign_float(0.0 - 1.0, pos_nan)));
    var xs: List<Float> = [pos_nan, 1.0, neg_inf, 0.0,
        neg_nan, pos_inf,
        float_from_bits(0 - 9223372036854775807 - 1),
        0.0 - 1.0];
    sort_floats_total(&mut xs);
    var order = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { order += ","; }
        if xs[i] != xs[i] {
            if float_bits(xs[i]) < 0 {
                order += "-NaN";
            } else {
                order += "+NaN";
            }
        } else {
            order += to_string(xs[i]);
        }
        i = i + 1;
    }
    println("sorted_total=" + order);
    return 0;
}
'''


def check_regex_sort(td):
    props = ucd_properties()
    cases = []
    expected = {}
    if props:
        # One positive sample (first codepoint) and, where a
        # neighbouring codepoint is outside, one negative per
        # property, straight from the UCD files.
        for prop in sorted(props):
            ranges = sorted(props[prop])
            inside = {cp for lo, hi in ranges
                      for cp in (lo, hi)}
            pos = ranges[0][0]
            key = "p_" + prop
            cases.append(
                f'    println("{key}=" + hit(&"\\\\p{{{prop}}}", '
                f'&chr({pos})));')
            expected[key] = "1"
            neg = None
            for cand in (pos - 1, ranges[0][1] + 1, 0x41, 0x20):
                if cand < 0 or cand > 0x10FFFF:
                    continue
                if 0xD800 <= cand <= 0xDFFF:
                    continue
                if not any(lo <= cand <= hi for lo, hi in ranges):
                    neg = cand
                    break
            if neg is not None:
                key = "n_" + prop
                cases.append(
                    f'    println("{key}=" + hit(&"\\\\p{{{prop}}}", '
                    f'&chr({neg})));')
                expected[key] = "0"
    extra = [
        ("alias_upper", r"\\p{Upper}", "A", "1"),
        ("alias_hex", r"\\p{Hex}", "f", "1"),
        ("alias_ahex_fullwidth", r"\\p{AHex}", "ｆ", "0"),
        ("hex_fullwidth", r"\\p{Hex_Digit}", "ｆ", "1"),
        ("prop_true", r"\\p{Uppercase=true}", "A", "1"),
        ("prop_false", r"\\p{Uppercase=false}", "a", "1"),
        ("prop_false_neg", r"\\p{Uppercase=false}", "A", "0"),
        ("negated_class", r"\\P{Math}", "a", "1"),
        ("in_class", r"[\\p{Greek}\\p{Math}]", "α", "1"),
        ("ascii", r"\\p{ASCII}", "a", "1"),
        ("ascii_neg", r"\\p{ASCII}", "α", "0"),
        ("assigned", r"\\p{Assigned}", "a", "1"),
        ("unknown_prop", r"\\p{Nope_Prop}", "a", "X"),
        ("unknown_value", r"\\p{Uppercase=maybe}", "a", "X"),
    ]
    for key, pattern, text, want in extra:
        cases.append(
            f'    println("{key}=" + hit(&"{pattern}", &"{text}"));')
        expected[key] = want
    source = PROBE.replace("__CASES__", "\n".join(cases))
    r, got = build_and_run(source, td, "regexsort15")
    check("regex/sort probe runs", r.returncode == 0,
          r.stderr[-1500:])
    bad = {k: (got.get(k), v) for k, v in expected.items()
           if got.get(k) != v}
    check(f"regex binary properties vs UCD ({len(expected)} cases)",
          not bad, str(list(bad.items())[:10]))
    check("float_bits pos NaN",
          got.get("bits_pos") == "9221120237041090560", str(got))
    check("float_bits neg NaN sign",
          got.get("bits_neg_sign") == "true", str(got))
    check("float bits roundtrip 1.0",
          got.get("roundtrip") == "4607182418800017408", str(got))
    check("-NaN < -inf totalOrder",
          got.get("neg_nan_lt_neg_inf") == "-1", str(got))
    check("+NaN > +inf totalOrder",
          got.get("pos_nan_gt_pos_inf") == "1", str(got))
    check("-NaN payload order reversed",
          got.get("neg_nan_payload") == "-1", str(got))
    check("-0.0 < +0.0 totalOrder",
          got.get("neg_zero") == "-1", str(got))
    check("collections -NaN totalOrder",
          got.get("collections_neg_nan") == "true", str(got))
    check("copysign sees NaN sign",
          got.get("copysign_neg_nan") == "-1"
          and got.get("copysign_pos_nan") == "1", str(got))
    check("sort_floats_total full order",
          got.get("sorted_total")
          in ("-NaN,-inf,-1,-0,0,1,inf,+NaN",
              "-NaN,-inf,-1,0,0,1,inf,+NaN"),
          str(got.get("sorted_total")))


def main():
    with tempfile.TemporaryDirectory() as td:
        check_fmt(td)
        check_debugger(td)
        check_studio()
        check_regex_sort(td)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
