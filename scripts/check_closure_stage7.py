#!/usr/bin/env python3
"""Closure stage-7 independent checks.

Registry over real TLS (openssl CA + curl + yevc CLI), JPEG
encoders decoded by ffmpeg/Pillow where those support the
format and by exact plane comparison otherwise, a crafted
partial-interleaved lossless scan and a crafted ICC matrix
profile compared against Pillow ImageCms, graphics3d /
resource / plugin / proptest probes with analytic expected
values, async-contract pass/fail programs, and the
outside-developer example. Prints a check count and exits
nonzero on any failure.
"""
import hashlib
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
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
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def run(cmd, env=None, timeout=180, cwd=None):
    full = dict(os.environ)
    full.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True,
                          env=full, timeout=timeout, cwd=cwd)


def build_yev(source, out, extra=None):
    cmd = [str(YEVC), "build", str(source), "-o", str(out)]
    if extra:
        cmd += extra
    return run(cmd, timeout=300)


def probe(td, name, body, imports):
    src = ROOT / f".stage7-{name}.yev"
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


# ---------------- registry over TLS ----------------

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def openssl(*args, cwd):
    r = subprocess.run(["openssl", *args], cwd=cwd,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr


def make_certs(td):
    ec = ["ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]
    openssl("req", "-x509", "-newkey", *ec, "-keyout", "ca.key",
            "-out", "ca.pem", "-days", "2", "-nodes",
            "-subj", "/CN=YEV stage7 ca",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            cwd=td)
    openssl("req", "-newkey", *ec, "-keyout", "leaf.key",
            "-out", "leaf.csr", "-nodes", "-subj", "/CN=localhost",
            cwd=td)
    Path(td, "leaf.ext").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=serverAuth\n")
    openssl("x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem",
            "-CAkey", "ca.key", "-CAcreateserial", "-out",
            "leaf.pem", "-days", "2", "-extfile", "leaf.ext",
            cwd=td)
    Path(td, "chain.pem").write_text(
        Path(td, "leaf.pem").read_text()
        + Path(td, "ca.pem").read_text())


class Server:
    def __init__(self, td, registry, port, env=None):
        full = dict(os.environ)
        full.update(env or {})
        self.proc = subprocess.Popen(
            [str(YEVC), "registry", "serve", str(registry),
             "--port", str(port),
             "--cert", str(Path(td, "chain.pem")),
             "--key", str(Path(td, "leaf.key")),
             "--max-requests", "400"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, start_new_session=True, env=full)
        time.sleep(2.5)

    def stop(self):
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            self.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
            self.proc.communicate(timeout=10)


def token_add(registry, owner):
    r = run([str(YEVC), "registry", "token", "add",
             str(registry), "--owner", owner])
    assert r.returncode == 0, r.stdout + r.stderr
    for line in r.stdout.splitlines():
        if line.startswith("yev_"):
            return line.strip()
    raise AssertionError("no token: " + r.stdout)


def make_lib(td, version, description="stage seven math"):
    lib = Path(td, f"mathx-{version}")
    (lib / "src").mkdir(parents=True, exist_ok=True)
    (lib / "yev.toml").write_text(
        '[package]\nname = "mathx"\nversion = "%s"\n'
        'description = "%s"\nlicense = "MIT"\n'
        'entry = "src/lib.yev"\n' % (version, description))
    (lib / "src" / "lib.yev").write_text(
        "fn quad(n: Int) -> Int { return n * 4; }\n")
    return lib


def curl(ca, url, method=None, data=None, token=None):
    cmd = ["curl", "-sS", "-w", "\n%{http_code}",
           "--cacert", str(ca)]
    if method:
        cmd += ["-X", method]
    if data is not None:
        cmd += ["-H", "Content-Type: application/json",
                "--data", data]
    if token:
        cmd += ["-H", f"Authorization: Bearer {token}"]
    cmd.append(url)
    r = run(cmd, timeout=60)
    body, _, code = r.stdout.rpartition("\n")
    return int(code or 0), body


def registry_checks(td):
    make_certs(td)
    registry = Path(td, "registry")
    registry.mkdir()
    ca = Path(td, "ca.pem")
    alice = token_add(registry, "alice")
    bob = token_add(registry, "bob")
    key1 = Path(td, "alice.yevkey")
    key2 = Path(td, "alice2.yevkey")
    check("keygen x2", run([str(YEVC), "keygen", str(key1)]).returncode == 0
          and run([str(YEVC), "keygen", str(key2)]).returncode == 0)
    port = free_port()
    base = f"https://127.0.0.1:{port}"
    env = {"YEV_REGISTRY_TOKEN": alice,
           "YEV_REGISTRY_CA_FILE": str(ca),
           "YEV_CACHE": str(Path(td, "cache"))}
    server = Server(td, registry, port)
    try:
        lib = make_lib(td, "1.0.0")
        r = run([str(YEVC), "publish", str(lib), base,
                 "--sign-key", str(key1)], env=env)
        check("publish signed 1.0.0", r.returncode == 0
              and "published" in r.stdout, r.stdout + r.stderr)

        code, body = curl(ca, base + "/search?q=math")
        data = json.loads(body) if code == 200 else {}
        results = data.get("results", [])
        check("search finds mathx with description/license",
              code == 200 and len(results) == 1
              and results[0]["name"] == "mathx"
              and "stage seven" in results[0]["description"]
              and results[0]["license"] == "MIT", body)
        code, body = curl(ca, base + "/search?q=nomatchhere")
        check("search no match is empty",
              code == 200 and json.loads(body)["results"] == [])

        # download counting: fetch a package file twice
        code, body = curl(ca, base + "/packages/mathx/1.0.0/files/yev.toml")
        check("file download", code == 200 and "mathx" in body, body)
        code, body = curl(ca, base + "/packages/mathx/1.0.0/files/yev.toml")
        code, body = curl(ca, base + "/search?q=mathx")
        downloads = json.loads(body)["results"][0]["downloads"]
        check("download count increments", downloads >= 2, body)

        # owner add/remove/transfer + auth failures
        code, _ = curl(ca, base + "/packages/mathx/owners",
                       "POST", '{"action":"add","owner":"bob"}',
                       token=bob)
        check("non-owner cannot add owner", code in (401, 403), str(code))
        r = run([str(YEVC), "registry", "owner", "add", base,
                 "mathx", "bob"], env=env)
        check("owner add via CLI", r.returncode == 0,
              r.stdout + r.stderr)
        code, body = curl(ca, base + "/packages/mathx/owners")
        check("owners list alice+bob",
              "alice" in body and "bob" in body, body)
        code, _ = curl(ca, base + "/packages/mathx/owners",
                       "POST", '{"action":"remove","owner":"alice"}',
                       token=alice)
        check("owner remove alice", code == 200, str(code))
        code, _ = curl(ca, base + "/packages/mathx/owners",
                       "POST", '{"action":"remove","owner":"bob"}',
                       token=bob)
        check("removing last owner refused", code >= 400, str(code))
        code, _ = curl(ca, base + "/packages/mathx/owners",
                       "POST",
                       '{"action":"transfer","owner":"alice"}',
                       token=bob)
        check("owner transfer back to alice", code == 200, str(code))

        # channels + advisories + sbom + audit head
        r = run([str(YEVC), "registry", "channel", base,
                 "mathx", "1.0.0", "stable"], env=env)
        check("channel set stable", r.returncode == 0,
              r.stdout + r.stderr)
        code, body = curl(ca, base + "/packages/mathx/channels")
        check("channels endpoint", code == 200
              and json.loads(body).get("channels", {}).get("stable") == "1.0.0", body)
        r = run([str(YEVC), "registry", "advisory", base, "mathx",
                 "1.0.0", "YEV-2026-1", "high",
                 "quad overflow", "1.0.1"], env=env)
        check("advisory add", r.returncode == 0, r.stdout + r.stderr)
        code, _ = curl(ca, base + "/packages/mathx/1.0.0/advisory",
                       "POST",
                       '{"id":"YEV-2026-1","severity":"low",'
                       '"summary":"dup"}', token=alice)
        check("duplicate advisory id refused", code == 409, str(code))
        code, body = curl(ca, base + "/packages/mathx/advisories")
        check("advisories endpoint", code == 200
              and "YEV-2026-1" in body, body)
        code, body = curl(ca, base + "/packages/mathx/1.0.0/sbom.json")
        sbom = json.loads(body) if code == 200 else {}
        check("SBOM CycloneDX with file hashes",
              sbom.get("bomFormat") == "CycloneDX"
              and any(c.get("hashes") for c in
                      sbom.get("components", [])), body)
        code, body = curl(ca, base + "/audit/head")
        head = json.loads(body) if code == 200 else {}
        check("audit head anchor", head.get("entries", 0) >= 5
              and len(head.get("head", "")) == 64, body)

        # signer rotation: wrong old key refused, right keys ok
        r = run([str(YEVC), "registry", "rotate-signer", base,
                 "mathx", "--old-key", str(key2),
                 "--new-key", str(key1)], env=env)
        check("rotation with wrong old key refused",
              r.returncode != 0, r.stdout + r.stderr)
        r = run([str(YEVC), "registry", "rotate-signer", base,
                 "mathx", "--old-key", str(key1),
                 "--new-key", str(key2)], env=env)
        check("signer rotation", r.returncode == 0,
              r.stdout + r.stderr)
        lib2 = make_lib(td, "1.0.1")
        r = run([str(YEVC), "publish", str(lib2), base,
                 "--sign-key", str(key1)], env=env)
        check("old signer can no longer publish",
              r.returncode != 0, r.stdout + r.stderr)
        r = run([str(YEVC), "publish", str(lib2), base,
                 "--sign-key", str(key2)], env=env)
        check("new signer publishes 1.0.1", r.returncode == 0,
              r.stdout + r.stderr)
        r = run([str(YEVC), "registry", "search", base, "math"],
                env=env)
        check("search CLI", r.returncode == 0 and "mathx" in r.stdout,
              r.stdout + r.stderr)
    finally:
        server.stop()

    r = run([str(YEVC), "registry", "audit-head", str(registry)])
    check("audit-head local CLI", r.returncode == 0
          and "head" in r.stdout, r.stdout + r.stderr)
    audit = (registry / ".registry" / "audit.log").read_text()
    check("audit log has no token text",
          alice not in audit and bob not in audit)

    # rate limiting on a fresh registry/server
    registry2 = Path(td, "registry2")
    registry2.mkdir()
    port2 = free_port()
    server = Server(td, registry2, port2,
                    env={"YEV_REGISTRY_RATE_LIMIT_PER_MIN": "3"})
    try:
        codes = [curl(ca, f"https://127.0.0.1:{port2}/search?q=x")[0]
                 for _ in range(5)]
        check("rate limit returns 429", 429 in codes, str(codes))
    finally:
        server.stop()


# ---------------- JPEG / ICC ----------------

def seg(marker, payload):
    return b"\xff" + bytes([marker]) + struct.pack(
        ">H", len(payload) + 2) + payload


def partial_interleaved_lossless():
    """8x4, 3 comps ids 1,2,3 (YCbCr), predictor 1.
    Scan 1 interleaves comps 1+2, scan 2 is comp 3 alone.
    Category codes: symbol k = 5-bit code k (custom DHT)."""
    w, h = 8, 4
    planes = [[(x * 20 + y * 7 + c * 50) % 256
               for y in range(h) for x in range(w)]
              for c in range(3)]
    out = b"\xff\xd8"
    sof = bytes([8]) + struct.pack(">HH", h, w) + bytes([3])
    for cid in (1, 2, 3):
        sof += bytes([cid, 0x11, 0])
    out += seg(0xC3, sof)
    counts = [0] * 16
    counts[4] = 17
    out += seg(0xC4, bytes([0]) + bytes(counts)
               + bytes(range(17)))

    def encode_scan(comps):
        bits = []

        def put(value, n):
            for i in range(n - 1, -1, -1):
                bits.append((value >> i) & 1)

        first = True
        for y in range(h):
            for x in range(w):
                for c in comps:
                    plane = planes[c]
                    value = plane[y * w + x]
                    if first:
                        px = 128
                    elif y == 0:
                        px = plane[x - 1] if x else 128
                    elif x == 0:
                        px = plane[(y - 1) * w]
                    else:
                        px = plane[y * w + x - 1]
                    diff = (value - px) % 256
                    if diff >= 128:
                        diff -= 256
                    cat = abs(diff).bit_length()
                    put(cat, 5)
                    if cat:
                        put(diff if diff > 0
                            else diff + (1 << cat) - 1, cat)
                first = False
        while len(bits) % 8:
            bits.append(1)
        data = bytearray()
        for i in range(0, len(bits), 8):
            byte = 0
            for bit in bits[i:i + 8]:
                byte = (byte << 1) | bit
            data.append(byte)
            if byte == 0xFF:
                data.append(0)
        return bytes(data)

    sos = bytes([2, 1, 0, 2, 0, 1, 0, 0])
    out += seg(0xDA, sos) + encode_scan([0, 1])
    sos = bytes([1, 3, 0, 1, 0, 0])
    out += seg(0xDA, sos) + encode_scan([2])
    out += b"\xff\xd9"
    return out, planes


def icc_matrix_profile():
    """Minimal matrix/TRC profile: sRGB primaries, gamma 2.2."""
    def s15(v):
        return struct.pack(">i", int(round(v * 65536)))

    def xyz(x, y, z):
        return b"XYZ " + b"\0" * 4 + s15(x) + s15(y) + s15(z)

    def curv_gamma(g):
        return b"curv" + b"\0" * 4 + struct.pack(
            ">I", 1) + struct.pack(">H", int(round(g * 256)))

    tags = [
        (b"rXYZ", xyz(0.4360657, 0.2224885, 0.0139160)),
        (b"gXYZ", xyz(0.3851471, 0.7168732, 0.0970764)),
        (b"bXYZ", xyz(0.1430661, 0.0606079, 0.7140961)),
        (b"rTRC", curv_gamma(2.2)),
        (b"gTRC", curv_gamma(2.2)),
        (b"bTRC", curv_gamma(2.2)),
    ]
    header = bytearray(128)
    header[36:40] = b"acsp"
    header[12:16] = b"mntr"
    header[16:20] = b"RGB "
    header[20:24] = b"XYZ "
    offset = 128 + 4 + 12 * len(tags)
    table = struct.pack(">I", len(tags))
    body = b""
    for sig, data in tags:
        table += sig + struct.pack(">II", offset, len(data))
        body += data
        offset += len(data)
    profile = bytes(header) + table + body
    return struct.pack(">I", len(profile)) + profile[4:]


JPEG_PROBE = r'''
fn write_bytes(path: &String, data: &String) -> Bool {
    return write_file(path, data);
}
fn main() -> Int {
    var canvas = gfx_canvas_new(16, 16, 0);
    var y = 0;
    while y < 16 {
        var x = 0;
        while x < 16 {
            canvas.set_pixel(x, y, gfx_rgb(x * 16, y * 16, (x + y) * 8));
            x = x + 1;
        }
        y = y + 1;
    }
    let w1 = write_bytes(&"lossless.jpg", &media_jpeg_encode_lossless(&canvas, 1));
    let w2 = write_bytes(&"arith.jpg", &media_jpeg_encode_arithmetic(&canvas, 92));
    // Lossless planes: predictors 0..7, precision 12/16,
    // point transform, restart interval -- exact compare.
    var ok = true;
    var predictor = 0;
    while predictor <= 7 {
        var samples: List<Int> = [];
        var i = 0;
        while i < 64 {
            samples.push((i * 37 + predictor * 11) % 256);
            i = i + 1;
        }
        let enc = media_jpeg_encode_lossless_planes(8, 8, 1, 8, predictor, 0, 0, &samples);
        match media_jpeg_decode(&enc) {
            Some(img) => {
                var j = 0;
                while j < 64 {
                    if img.plane_samples[j] != samples[j] {
                        ok = false;
                    }
                    j = j + 1;
                }
            },
            None => { ok = false; },
        };
        predictor = predictor + 1;
    }
    println("predictors " + to_string(ok));
    var samples12: List<Int> = [];
    var i = 0;
    while i < 64 {
        samples12.push((i * 61) % 4096);
        i = i + 1;
    }
    let enc12 = media_jpeg_encode_lossless_planes(8, 8, 1, 12, 2, 0, 3, &samples12);
    match media_jpeg_decode(&enc12) {
        Some(img) => {
            var exact = img.precision == 12;
            var j = 0;
            while j < 64 {
                if img.plane_samples[j] != samples12[j] {
                    exact = false;
                }
                j = j + 1;
            }
            println("lossless12 restart " + to_string(exact));
        },
        None => { println("lossless12 restart false"); },
    };
    // Point transform 2 on 10-bit: decoded = (v >> 2) << 2.
    var samples10: List<Int> = [];
    i = 0;
    while i < 64 {
        samples10.push((i * 17) % 1024);
        i = i + 1;
    }
    let enc10 = media_jpeg_encode_lossless_planes(8, 8, 1, 10, 1, 2, 0, &samples10);
    match media_jpeg_decode(&enc10) {
        Some(img) => {
            var exact = true;
            var j = 0;
            while j < 64 {
                if img.plane_samples[j] != (samples10[j] >> 2) * 4 {
                    exact = false;
                }
                j = j + 1;
            }
            println("point transform " + to_string(exact));
        },
        None => { println("point transform false"); },
    };
    // 12-bit DCT planes + arithmetic DCT planes.
    let jpg12 = media_jpeg_encode_planes(8, 8, 1, 12, false, 95, &samples12);
    let w3 = write_bytes(&"gray12.jpg", &jpg12);
    match media_jpeg_decode(&jpg12) {
        Some(img) => {
            println("dct12 precision " + to_string(img.precision));
        },
        None => { println("dct12 precision 0"); },
    };
    // Partial interleaved scan file written by the harness.
    match read_file(&"partial.jpg") {
        Ok(data) => {
            match media_jpeg_decode(&data) {
                Some(img) => {
                    println("partial " + to_string(img.width) + "x" + to_string(img.height) + " planes " + to_string(img.plane_samples.len()));
                    var text = "";
                    var j = 0;
                    while j < img.plane_samples.len() {
                        text = text + to_string(img.plane_samples[j]) + " ";
                        j = j + 1;
                    }
                    let w4 = write_bytes(&"partial.txt", &text);
                },
                None => { println("partial FAILED"); },
            };
        },
        Err(e) => { println("partial FAILED"); },
    };
    // ICC: apply harness profile to a known pixel.
    match read_file(&"profile.icc") {
        Ok(profile) => {
            var one = gfx_canvas_new(1, 1, gfx_rgb(200, 100, 50));
            match media_icc_apply_to_srgb(&one, &profile) {
                Ok(out) => {
                    let p = out.get_pixel(0, 0);
                    println("icc " + to_string(gfx_red_of(p)) + "," + to_string(gfx_green_of(p)) + "," + to_string(gfx_blue_of(p)));
                },
                Err(e) => { println("icc ERR " + e); },
            };
        },
        Err(e) => { println("icc ERR read"); },
    };
    println("wrote " + to_string(w1 && w2 && w3));
    return 0;
}
'''



def arith_scan_ok(raw):
    """Decode the SOF9 scan with tests/jpeg_arith12's
    independent QM decoder; reconstruct the Y plane by
    naive IDCT and compare with the probe gradient."""
    import importlib.util
    import math
    spec = importlib.util.spec_from_file_location(
        "jpeg_arith12",
        ROOT / "tests" / "jpeg_arith12" / "run_all.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # parse segments: DQT tables + SOS scan data
    quant = {}
    scan = None
    i = 2
    while i < len(raw) - 1:
        assert raw[i] == 0xFF
        marker = raw[i + 1]
        if marker == 0xD9:
            break
        length = struct.unpack(">H", raw[i + 2:i + 4])[0]
        payload = raw[i + 4:i + 2 + length]
        if marker == 0xDB:
            at = 0
            while at < len(payload):
                pq, tq = payload[at] >> 4, payload[at] & 15
                at += 1
                if pq:
                    vals = [struct.unpack(
                        ">H", payload[at + 2 * j:at + 2 * j + 2])[0]
                        for j in range(64)]
                    at += 128
                else:
                    vals = list(payload[at:at + 64])
                    at += 64
                quant[tq] = vals
        if marker == 0xDA:
            scan = raw[i + 2 + length:-2]
            break
        i += 2 + length
    if scan is None or 0 not in quant:
        return False
    dec = mod.ArithDecoder(scan)
    contexts = [0, 0, 0]
    dc_pred = [0, 0, 0]
    y_blocks = []
    try:
        for _mcu in range(4):  # 16x16, 4:4:4 -> 2x2 MCUs
            for c in range(3):
                tbl = 0 if c == 0 else 1
                diff, contexts[c] = mod.arith_decode_dc_diff(
                    dec, tbl, contexts[c], 0, 1)
                dc_pred[c] += diff
                coeffs = [0] * 64
                coeffs[0] = dc_pred[c]
                mod.arith_decode_ac_first(
                    dec, tbl, coeffs, 1, 63, 0, 5)
                if c == 0:
                    y_blocks.append(coeffs)
    except Exception:
        return False
    # naive IDCT of Y blocks (quant table 0, zigzag order)
    plane = [[0.0] * 16 for _ in range(16)]
    for b, coeffs in enumerate(y_blocks):
        bx, by = (b % 2) * 8, (b // 2) * 8
        deq = [0.0] * 64
        for k in range(64):
            deq[mod.ZIG[k]] = coeffs[mod.ZIG[k]] * quant[0][k]
        for yy in range(8):
            for xx in range(8):
                total = 0.0
                for v in range(8):
                    for u in range(8):
                        cu = 1 / math.sqrt(2) if u == 0 else 1.0
                        cv = 1 / math.sqrt(2) if v == 0 else 1.0
                        total += (cu * cv * deq[v * 8 + u]
                                  * math.cos((2 * xx + 1) * u
                                             * math.pi / 16)
                                  * math.cos((2 * yy + 1) * v
                                             * math.pi / 16))
                plane[by + yy][bx + xx] = total / 4 + 128
    err = 0.0
    for yy in range(16):
        for xx in range(16):
            r, g, bl = xx * 16, yy * 16, (xx + yy) * 8
            expect = 0.299 * r + 0.587 * g + 0.114 * bl
            err += abs(plane[yy][xx] - expect)
    return err / 256 < 12


def jpeg_checks(td):
    data, planes = partial_interleaved_lossless()
    Path(td, "partial.jpg").write_bytes(data)
    Path(td, "profile.icc").write_bytes(icc_matrix_profile())
    r = probe(td, "jpegprobe", JPEG_PROBE, ["media"])
    out = r.stdout + r.stderr
    check("jpeg probe runs", r.returncode == 0, out)
    for marker in ["predictors true", "lossless12 restart true",
                   "point transform true", "dct12 precision 12",
                   "partial 8x4", "wrote true"]:
        check(f"jpeg {marker}", marker in out, out)
    # partial planes exact vs crafted values
    text = Path(td, "partial.txt").read_text().split()
    got = [int(v) for v in text]
    expect = planes[0] + planes[1] + planes[2]
    check("partial interleaved planes exact", got == expect,
          f"{got[:8]} vs {expect[:8]} len {len(got)}/{len(expect)}")
    # ffmpeg decodes lossless + 12-bit (its mjpeg decoder
    # refuses arithmetic coding type c9, so SOF9 is decoded
    # below with the repo's from-spec Python QM decoder).
    for name in ["lossless.jpg", "gray12.jpg"]:
        r = run(["ffmpeg", "-v", "error", "-i",
                 str(Path(td, name)), "-f", "null", "-"],
                timeout=60)
        check(f"ffmpeg decodes {name}", r.returncode == 0,
              r.stderr)
    # Pillow decodes 12-bit? libjpeg usually refuses; record
    # only that the file is a well-formed JPEG marker stream.
    raw = Path(td, "gray12.jpg").read_bytes()
    check("12-bit file is JPEG with SOF1",
          raw[:2] == b"\xff\xd8" and b"\xff\xc1" in raw)
    raw = Path(td, "arith.jpg").read_bytes()
    check("arithmetic file has SOF9", b"\xff\xc9" in raw)
    check("arithmetic scan decodes with from-spec QM decoder",
          arith_scan_ok(raw))
    # ICC vs Pillow ImageCms
    icc_line = [l for l in out.splitlines() if l.startswith("icc ")]
    try:
        from PIL import Image, ImageCms
        import io as _io
        profile = ImageCms.ImageCmsProfile(
            _io.BytesIO(icc_matrix_profile()))
        srgb = ImageCms.createProfile("sRGB")
        img = Image.new("RGB", (1, 1), (200, 100, 50))
        converted = ImageCms.profileToProfile(
            img, profile, srgb, outputMode="RGB")
        expect_px = converted.getpixel((0, 0))
        got_px = tuple(int(v) for v in
                       icc_line[0][4:].split(","))
        check("ICC matrix/TRC matches Pillow ImageCms (±3)",
              all(abs(a - b) <= 3
                  for a, b in zip(got_px, expect_px)),
              f"{got_px} vs {expect_px}")
    except Exception as e:  # Pillow without lcms
        check("ICC matrix/TRC matches Pillow ImageCms (±3)",
              False, f"Pillow ImageCms unavailable: {e}")


# ---------------- engines / plugin / proptest ----------------

ENGINE_PROBE = r'''
fn hook(name: String) -> String {
    println("hook " + name);
    return name;
}
fn main() -> Int {
    // OBJ export/import round-trip + negative indices.
    let obj = "v 0 0 0\nv 1 0 0\nv 0 1 0\nf -3 -2 -1\n";
    let parsed = g3_obj_parse(&obj, 16711680);
    println("obj negative " + to_string(parsed.ok) + " " + to_string(parsed.mesh.indices.len()));
    let exported = g3_obj_export(&parsed.mesh);
    let reparsed = g3_obj_parse(&exported, 16711680);
    println("obj roundtrip " + to_string(reparsed.ok) + " " + to_string(reparsed.mesh.vertices.len()));
    // Texture bilinear midpoint + wrap.
    var tex = gfx_canvas_new(2, 1, gfx_rgb(0, 0, 0));
    tex.set_pixel(1, 0, gfx_rgb(100, 0, 0));
    let mid = g3_texture_sample(&tex, 0.5, 0.5, true, false);
    println("bilinear " + to_string(gfx_red_of(mid)));
    let wrapped = g3_texture_sample(&tex, 1.25, 0.5, false, true);
    println("wrap " + to_string(gfx_red_of(wrapped)));
    // Skinning: one bone translating +10 x, weight 1.
    var mesh = g3_mesh_new();
    g3_mesh_add_vertex(&mut mesh, g3_vec(1.0, 2.0, 3.0));
    var bones: List<Mat4> = [g3_mat_translation(10.0, 0.0, 0.0)];
    var idx: List<Int> = [0];
    var weights: List<Float> = [1.0];
    let skinned = g3_skin_mesh(&mesh, &idx, &weights, 1, &bones);
    println("skinned x " + to_string(toInt(skinned.vertices[0].x)));
    // Blinn-Phong: facing light is brighter than away.
    let material = g3_material_new(gfx_rgb(200, 200, 200));
    let lit = g3_shade_blinn_phong(&material, &g3_vec(0.0, 0.0, 1.0), &g3_vec(0.0, 0.0, 1.0), &g3_vec(0.0, 0.0, 1.0));
    let dark = g3_shade_blinn_phong(&material, &g3_vec(0.0, 0.0, 1.0), &g3_vec(0.0, 0.0, 0.0 - 1.0), &g3_vec(0.0, 0.0, 1.0));
    println("blinn " + to_string(gfx_red_of(lit) > gfx_red_of(dark)));
    // Shadow map: point under a triangle is shadowed.
    var occluder = g3_mesh_new();
    g3_mesh_add_vertex(&mut occluder, g3_vec(0.0 - 2.0, 2.0, 0.0 - 2.0));
    g3_mesh_add_vertex(&mut occluder, g3_vec(2.0, 2.0, 0.0 - 2.0));
    g3_mesh_add_vertex(&mut occluder, g3_vec(0.0, 2.0, 2.0));
    g3_mesh_add_triangle(&mut occluder, 0, 1, 2, 0);
    let shadow = g3_shadow_map_build(&occluder, &g3_vec(0.0, 1.0, 0.0), &g3_vec(0.0, 0.0, 0.0), 3.0, 32);
    let under = g3_shadow_factor(&shadow, &g3_vec(0.0, 0.0, 0.0), 0.01);
    let beside = g3_shadow_factor(&shadow, &g3_vec(2.9, 0.0, 2.9), 0.01);
    println("shadow under " + to_string(toInt(under * 100.0)) + " beside " + to_string(toInt(beside * 100.0)));
    // AA render produces the scene colour somewhere.
    let camera = g3_camera_new(g3_vec(0.0, 0.0, 4.0), g3_vec(0.0, 0.0, 0.0));
    var scene = g3_scene_new(camera, g3_vec(0.0, 0.0, 1.0), 0);
    var tri = g3_mesh_new();
    g3_mesh_add_vertex(&mut tri, g3_vec(0.0 - 1.0, 0.0 - 1.0, 0.0));
    g3_mesh_add_vertex(&mut tri, g3_vec(1.0, 0.0 - 1.0, 0.0));
    g3_mesh_add_vertex(&mut tri, g3_vec(0.0, 1.0, 0.0));
    g3_mesh_add_triangle(&mut tri, 0, 1, 2, gfx_rgb(255, 0, 0));
    g3_scene_add(&mut scene, tri, g3_material_new(gfx_rgb(255, 0, 0)));
    var screen = gfx_canvas_new(16, 16, 0);
    let drawn = g3_scene_render_aa(&mut screen, &scene, false);
    println("aa drawn " + to_string(drawn));

    // Resource extract with nested dirs + zip for harness.
    var bundle = resource_new();
    let a1 = resource_add_text(&mut bundle, &"a/b/c.txt", &"nested");
    let a2 = resource_add_text(&mut bundle, &"top.json", &"{}");
    let zipped = resource_bundle_to_zip(&bundle);
    let wz = write_file(&"bundle.zip", &zipped);
    let extracted = resource_extract_all_mkdir(&bundle, &"outdir");
    println("extract " + to_string(extracted.written == 2 && extracted.error.len() == 0) + " " + to_string(a1 && a2 && wz));
    // Tampered serialized bundle: index must refuse.
    let serialized = resource_serialize(&bundle);
    let tampered = serialized.slice(0, 20) + "X" + serialized.slice(21, serialized.len());
    let bad_index = resource_index_parse(&tampered);
    println("tamper index ok " + to_string(bad_index.ok));
    // Signature tamper: different bundle must not verify.
    var seed: List<Int> = [];
    var i = 0;
    while i < 32 {
        seed.push(i + 7);
        i = i + 1;
    }
    match resource_sign_bundle(&bundle, &seed) {
        Some(sig) => {
            match ed25519_public_key(&seed) {
                Some(pk) => {
                    var other = resource_new();
                    let a3 = resource_add_text(&mut other, &"x.txt", &"y");
                    println("sig verify " + to_string(resource_verify_bundle_signature(&bundle, &pk, &sig)) + " tamper " + to_string(resource_verify_bundle_signature(&other, &pk, &sig)));
                },
                None => { println("sig verify false tamper true"); },
            };
        },
        None => { println("sig verify false tamper true"); },
    };

    // Plugin hot reload preserves calls; ABI gate.
    var no_perms: List<String> = [];
    var reg = plugin_registry_new(&no_perms, 0);
    let src1 = "// @plugin name=p version=1.0.0\n// @capability cap\n// @abi 3\n// @entry run_it\nfn run_it() -> Int { return 1; }\n";
    let w = write_file(&"plug.yev", &src1);
    let loaded = plugin_load(&mut reg, &src1);
    let bound = plugin_register_handler(&mut reg, &"cap");
    println("plugin loaded " + to_string(loaded.ok && bound && w));
    println("abi compat host2 " + to_string(plugin_abi_compatible(&reg, &"p", 2)) + " host3 " + to_string(plugin_abi_compatible(&reg, &"p", 3)));
    let same = plugin_reload_file(&mut reg, &"plug.yev");
    println("reload unchanged " + to_string(same.ok) + " " + to_string(same.changed));
    let src2 = "// @plugin name=p version=1.0.0\n// @capability cap\n// @abi 3\n// @entry run_it\nfn run_it() -> Int { return 2; }\n";
    let w2 = write_file(&"plug.yev", &src2);
    let changed = plugin_reload_file(&mut reg, &"plug.yev");
    println("reload changed " + to_string(changed.ok) + " " + to_string(changed.changed) + " " + to_string(w2));
    return 0;
}
'''

PROP_PROBE = r'''
fn step(state: Int, command: Int) -> Int {
    if command == 0 {
        return state + 1;
    }
    return state - 1;
}
fn nonneg(state: Int) -> Bool {
    return state >= 0;
}
fn small(x: Int) -> Bool {
    return x < 50;
}
fn record_ok(fields: &List<Int>) -> Bool {
    return fields[0] + fields[1] < 10;
}
fn main() -> Int {
    // Stateful: decrement below zero must be found + shrunk
    // to a single decrement command.
    let cfg = prop_config_cases(7, 200);
    let model = PropStateful { step: step, invariant: nonneg };
    let result = prop_run_stateful(&"counter", &cfg, 0, 2, 16, &model);
    println("stateful passed " + to_string(result.passed) + " cex " + result.counterexample);
    // Failure DB round-trip.
    let saved = prop_failure_db_save(&"failures.txt", &result);
    let loaded = prop_failure_db_load(&"failures.txt");
    println("failure db " + to_string(saved) + " " + to_string(loaded.len()));
    if loaded.len() > 0 {
        println("failure db entry " + loaded[0].name + " " + to_string(loaded[0].seed));
    }
    // Guided run finds x >= 50 and reports buckets.
    let pred = PropPredInt { p: small };
    let guided = prop_run_int_guided(&"small", &cfg, 0, 100, 10, &pred);
    println("guided passed " + to_string(guided.passed) + " cex " + guided.counterexample);
    // Record shrink toward lows.
    var lows: List<Int> = [0, 0];
    var highs: List<Int> = [20, 20];
    let rpred = PropPredRecord { p: record_ok };
    let record = prop_run_record(&"record", &cfg, &lows, &highs, &rpred);
    println("record passed " + to_string(record.passed) + " cex " + record.counterexample);
    return 0;
}
'''

CONTRACT_PASS = r'''
trait Fetcher {
    async fn fetch(self: Self) -> Int
        ensures result > 0;
}
struct Source {
    base: Int,
}
impl Fetcher for Source {
    async fn fetch(self: Self) -> Int {
        return self.base + 1;
    }
}
async fn checked(x: Int) -> Int
    requires x >= 0
    ensures result == old(x) * 2
{
    return x * 2;
}
async fn main() -> Int {
    println(await checked(21));
    let s = Source { base: 41 };
    println(await s.fetch());
    return 0;
}
'''

CONTRACT_FAIL = r'''
async fn checked(x: Int) -> Int
    requires x >= 0
    ensures result == x * 2
{
    return x * 2 + 1;
}
async fn main() -> Int {
    println(await checked(21));
    return 0;
}
'''


def engine_checks(td):
    r = probe(td, "engineprobe", ENGINE_PROBE,
              ["graphics3d", "resource", "plugin"])
    out = r.stdout + r.stderr
    check("engine probe runs", r.returncode == 0, out)
    for marker in ["obj negative true 3", "obj roundtrip true 3",
                   "bilinear 50", "wrap 0", "skinned x 11",
                   "blinn true", "aa drawn",
                   "extract true true", "tamper index ok false",
                   "sig verify true tamper false",
                   "plugin loaded true",
                   "abi compat host2 false host3 true",
                   "reload unchanged true false",
                   "reload changed true true"]:
        check(f"engine {marker}", marker in out, out)
    shadow = [l for l in out.splitlines()
              if l.startswith("shadow under")]
    if shadow:
        parts = shadow[0].split()
        under, beside = int(parts[2]), int(parts[4])
        check("shadow factor under < beside",
              under < beside and beside == 100, shadow[0])
    else:
        check("shadow factor under < beside", False, out)
    nested = Path(td, "outdir", "a", "b", "c.txt")
    check("extract created nested dirs",
          nested.exists() and nested.read_text() == "nested")
    with zipfile.ZipFile(Path(td, "bundle.zip")) as z:
        names = z.namelist()
        manifest = z.read(".yevres-manifest").decode()
        payload = z.read("a/b/c.txt").decode()
    expect_hash = hashlib.sha256(b"nested").hexdigest()
    check("python zipfile reads bundle + manifest hash",
          "a/b/c.txt" in names and payload == "nested"
          and expect_hash in manifest, manifest)

    r = probe(td, "propprobe", PROP_PROBE, ["proptest"])
    out = r.stdout + r.stderr
    check("proptest probe runs", r.returncode == 0, out)
    for marker in ["stateful passed false cex [1]",
                   "failure db true 1",
                   "failure db entry counter 7",
                   "guided passed false",
                   "record passed false"]:
        check(f"proptest {marker}", marker in out, out)

    r = probe(td, "contractpass", CONTRACT_PASS, [])
    check("async contracts pass (free + trait inheritance)",
          r.returncode == 0 and "42" in r.stdout, r.stdout + r.stderr)
    r = probe(td, "contractfail", CONTRACT_FAIL, [])
    check("async ensures failure is caught",
          r.returncode != 0, r.stdout + r.stderr)


def example_checks(td):
    out = Path(td, "stage7_example")
    r = build_yev(ROOT / "examples" / "stage7_closure.yev", out)
    check("outside example builds", r.returncode == 0,
          r.stdout + r.stderr)
    if r.returncode != 0:
        return
    r = run([str(out)], timeout=120, cwd=td)
    text = r.stdout + r.stderr
    check("outside example runs", r.returncode == 0, text)
    for marker in ["lossless 90,60,75", "arith 8x8",
                   "12bit precision 12", "obj ok true",
                   "zip bundle ok true", "signed true",
                   "plugin true abi 2", "async contract 42",
                   "property counter: PASS"]:
        check(f"example {marker}", marker in text, text)


def main():
    assert YEVC.exists(), "build yevc first (cargo build --release)"
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        registry_checks(td)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        jpeg_checks(td)
        engine_checks(td)
        example_checks(td)
    passed = sum(CHECKS)
    print(f"closure stage7: {passed}/{len(CHECKS)} checks passed")
    if passed != len(CHECKS):
        print("CHECK CLOSURE STAGE7 FAILED")
        return 1
    print("CHECK CLOSURE STAGE7 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
