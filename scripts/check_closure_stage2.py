#!/usr/bin/env python3
"""Closure stage 2 independent reference checks.

Tracks: TLS/crypto remainders (SHA-384/512 chains and
signature schemes, multi-ALPN, SNI certificate selection,
ticket-key rotation), JPEG remainders (EXIF orientation,
ICC/JFIF/COM metadata, DNL height, lossless SOF3, raw
planes), LSP/Studio remainders (cross-file references and
rename, range formatting, selection ranges, Studio package
viewer + UI preview), generators/actors remainders (lazy
combinators, Stream bridge, supervisor terminate/restart/
template children/jitter).

References are independent of the implementation: OpenSSL
and Python ssl for TLS, Pillow for JPEG orientation,
a from-spec Python lossless-JPEG encoder, ffmpeg ljpeg,
and plain Python computation for generator results.
Mandatory TLS verification is re-checked (wrong CA and
wrong hostname still fail) -- there is no skip-verify.
"""
import json
import os
import socket
import ssl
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


YEVC = ROOT / "target" / "release" / "yevc"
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


def build(source: str, tmp: Path, name: str) -> Path:
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=60):
    return subprocess.run([str(exe), *args], capture_output=True,
                          text=True, timeout=timeout)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- generators
GEN_SRC = f"""
import "{ROOT}/std/generator.yev";
import "{ROOT}/std/supervision.yev";

fn dbl(x: Int) -> Int {{ return x * 2; }}
fn even(x: &Int) -> Bool {{ return x % 2 == 0; }}
fn add(a: Int, b: Int) -> Int {{ return a + b; }}
fn inc(x: Int) -> Int {{ return x + 1; }}
fn lt10(x: &Int) -> Bool {{ return x < 10; }}
fn pair_sum(p: GenPair<Int, Int>) -> Int {{ return p.first + p.second; }}
lazy generator fn counted(limit: Int, done: Channel<Int>) -> Int {{
    defer {{ done.send(1); }}
    var i = 0;
    loop {{
        if i >= limit {{ return; }}
        yield i;
        i += 1;
    }}
}}
fn main() -> Int {{
    // map/filter/take over an infinite-ish range
    println(gen_fold(gen_take(gen_map(gen_filter(
        gen_range(0, 1000000, 1), even), dbl), 5), 0, add));
    // scan: 0,1,3,6,10
    println(gen_fold(gen_scan(gen_range(1, 5, 1), 0, add), 0, add));
    // zip + enumerate
    println(gen_fold(gen_map(gen_zip(gen_range(0, 4, 1),
        gen_range(10, 14, 1)), pair_sum), 0, add));
    var idx_sum = 0;
    for p in gen_enumerate(gen_from_list(["a", "b", "c"])) {{
        idx_sum += p.first;
    }}
    println(idx_sum);
    // chain / chunk / step_by / drop_while / take_while
    println(gen_count(gen_chain(gen_range(0, 3, 1), gen_range(0, 2, 1))));
    println(gen_count(gen_chunk(gen_range(0, 10, 1), 3)));
    println(gen_fold(gen_step_by(gen_range(0, 20, 1), 3), 0, add));
    println(gen_fold(gen_drop_while(gen_range(0, 20, 1), lt10), 0, add));
    println(gen_fold(gen_take_while(gen_range(0, 20, 1), lt10), 0, add));
    // repeat / iterate / cycle with take
    println(gen_fold(gen_take(gen_repeat(7), 4), 0, add));
    println(gen_fold(gen_take(gen_iterate(1, dbl), 5), 0, add));
    println(gen_fold(gen_take(gen_cycle([1, 2, 3]), 7), 0, add));
    // flat_map
    println(gen_count(gen_flat_map(gen_range(0, 3, 1),
        |x: Int| -> Generator<Int> {{ return gen_range(0, x, 1); }})));
    // any/all/find short-circuit on infinite source
    println(gen_any(gen_iterate(1, inc), |x: &Int| -> Bool {{ return x > 100; }}));
    println(gen_all(gen_take(gen_range(0, 100, 1), 5), lt10));
    match gen_find(gen_iterate(0, inc), |x: &Int| -> Bool {{ return x == 42; }}) {{
        Some(v) => println(v),
        None => println(0 - 1)
    }};
    // cleanup: closing a composed generator runs producer defer
    let done: Channel<Int> = channel(8);
    var composed = gen_map(counted(1000000, done), dbl);
    match composed.next() {{ Some(v) => println(v), None => println(0 - 9) }};
    println(composed.close());
    println(done.len());
    // Stream bridge with cancellation
    let token = cancel_token();
    let stream = gen_to_stream(gen_range(0, 5, 1), 2, token);
    println(stream_collect(stream).len());
    // supervisor: terminate / restart / template children
    let starts: Channel<Int> = channel(64);
    let config = supervisor_config_jitter(
        RestartStrategy::OneForOne, 5, 5000, 10, 100, 20);
    let spec = child_spec("worker", |tok: CancelToken| -> ChildExit {{
        starts.send(1);
        while !tok.is_cancelled() {{ sleep_ms(2); }}
        return ChildExit::Normal;
    }}, RestartType::Permanent, 500);
    match supervisor_start(config, [spec]) {{
        Ok(sup) => {{
            sleep_ms(50);
            println(supervisor_terminate_child(sup, "worker"));
            sleep_ms(50);
            let infos = supervisor_which_children(sup);
            println(infos.len());
            println(infos[0].running);
            println(supervisor_restart_child(sup, "worker"));
            sleep_ms(50);
            println(supervisor_which_children(sup)[0].running);
            println(supervisor_terminate_child(sup, "nope"));
            let template = child_template(|id: String| -> ChildSpec {{
                return child_spec(id, |tok: CancelToken| -> ChildExit {{
                    while !tok.is_cancelled() {{ sleep_ms(2); }}
                    return ChildExit::Normal;
                }}, RestartType::Temporary, 500);
            }});
            println(supervisor_start_template_child(sup, template, "job"));
            println(supervisor_start_template_child(sup, template, "job"));
            let report = supervisor_shutdown(sup);
            println(report.children.len());
            println(starts.len());
        }},
        Err(reason) => println(reason)
    }};
    return 0;
}}
"""


def test_generators_actors(tmp):
    exe = build(GEN_SRC, tmp, "gen_probe")
    result = run(exe, timeout=120)
    lines = result.stdout.strip().splitlines()
    expected = [
        str(sum(x * 2 for x in range(0, 1000000) if x % 2 == 0) if False
            else sum([0, 4, 8, 12, 16])),
        str(sum([0, 1, 3, 6, 10])),
        str(sum((i) + (10 + i) for i in range(4))),
        "3", "5", "4",
        str(sum(range(0, 20, 3))),
        str(sum(range(10, 20))),
        str(sum(range(0, 10))),
        "28", str(1 + 2 + 4 + 8 + 16), str(1 + 2 + 3 + 1 + 2 + 3 + 1),
        "3", "true", "true", "42",
        "0", "true", "1",
        "5",
        "true", "1", "false", "true", "true", "false",
        "job-1", "job-2", "3", "2",
    ]
    check(result.returncode == 0, "generator/actor probe exits 0",
          result.stdout + result.stderr)
    check(lines == expected, "generator/actor results match Python reference",
          f"got {lines} want {expected}")


# ---------------------------------------------------------------- JPEG
JPEG_SRC = f"""
import "{ROOT}/std/media.yev";
fn main() -> Int {{
    match read_file(&arg(1)) {{
        Ok(data) => {{
            let meta = media_jpeg_metadata(&data);
            println(meta.ok);
            println(meta.orientation);
            println(meta.jfif_major);
            println(meta.density_units);
            println(meta.density_x);
            println(meta.icc_profile.len());
            println(meta.icc_chunks);
            println(meta.comment);
            match media_jpeg_decode_oriented(&data) {{
                Ok(img) => {{
                    println(img.width);
                    println(img.height);
                    println(img.components);
                    println(img.precision);
                    var i = 0;
                    while i < img.canvas.pixels.len() {{
                        println(img.canvas.pixels[i]);
                        i += 1;
                    }}
                    println("planes");
                    println(img.plane_widths.len());
                    i = 0;
                    while i < img.plane_samples.len() {{
                        println(img.plane_samples[i]);
                        i += 1;
                    }}
                }},
                Err(e) => println(e)
            }};
        }},
        Err(e) => println(e)
    }};
    return 0;
}}
"""


def jpeg_probe(exe, path):
    result = run(exe, [str(path)], timeout=120)
    lines = result.stdout.strip().splitlines()
    head = lines[:12]
    pixels, planes = [], []
    if "planes" in lines:
        at = lines.index("planes")
        pixels = [int(x) for x in lines[12:at]]
        planes = [int(x) for x in lines[at + 2:]]
    return head, pixels, planes, result


def test_jpeg(tmp):
    from PIL import Image, ImageOps
    exe = build(JPEG_SRC, tmp, "jpeg_probe")
    base = Image.new("RGB", (17, 9))
    for y in range(9):
        for x in range(17):
            base.putpixel((x, y), ((x * 37 + y * 11) % 256,
                                   (x * 3 + y * 53) % 256,
                                   (x * x + y * 7) % 256))
    for orientation in range(1, 9):
        exif = Image.Exif()
        exif[274] = orientation
        path = tmp / f"orient{orientation}.jpg"
        base.save(path, quality=100, subsampling=0, exif=exif)
        head, pixels, _planes, _r = jpeg_probe(exe, path)
        ref = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        ref_pixels = [(r << 16) | (g << 8) | b for r, g, b in ref.getdata()]
        check(head[1] == str(orientation), f"EXIF orientation {orientation} read")
        check(head[8] == str(ref.width) and head[9] == str(ref.height),
              f"EXIF orientation {orientation} dimensions")
        worst = max((abs(((p >> s) & 255) - ((q >> s) & 255))
                     for p, q in zip(pixels, ref_pixels) for s in (16, 8, 0)),
                    default=999)
        check(len(pixels) == len(ref_pixels) and worst <= 3,
              f"EXIF orientation {orientation} pixels match Pillow (worst {worst})")
    # ICC multi-chunk, chunks written out of order + COM + JFIF density
    profile = bytes(range(256)) * 3
    path = tmp / "icc.jpg"
    base.save(path, quality=95, dpi=(200, 100), comment=b"stage2 comment")
    data = bytearray(path.read_bytes())
    # Insert APP2 ICC chunks (3 chunks, order 2,1,3) after SOI.
    chunks = [profile[i:i + 300] for i in range(0, len(profile), 300)]
    segments = b""
    for index in (2, 1, 3):
        payload = b"ICC_PROFILE\x00" + bytes([index, len(chunks)]) + chunks[index - 1]
        segments += b"\xff\xe2" + struct.pack(">H", len(payload) + 2) + payload
    data[2:2] = segments
    path.write_bytes(bytes(data))
    head, _p, _pl, _r = jpeg_probe(exe, path)
    check(head[5] == str(len(profile)) and head[6] == "3",
          "ICC profile reassembled from out-of-order chunks", str(head))
    check(head[7] == "stage2 comment", "COM comment read", str(head))
    check(head[3] in ("1", "2") and head[4] != "0",
          "JFIF density read", str(head))
    # DNL-defined height: zero the SOF height, insert DNL before EOI.
    path2 = tmp / "dnl.jpg"
    base.save(path2, quality=95, subsampling=0)
    raw = bytearray(path2.read_bytes())
    i = 2
    while i < len(raw) - 1:
        assert raw[i] == 0xFF
        marker = raw[i + 1]
        if marker == 0xDA:
            break
        length = (raw[i + 2] << 8) | raw[i + 3]
        if marker in (0xC0, 0xC1, 0xC2):
            raw[i + 5] = 0
            raw[i + 6] = 0
        i += 2 + length
    dnl = b"\xff\xdc\x00\x04" + struct.pack(">H", base.height)
    raw[-2:-2] = dnl
    path2.write_bytes(bytes(raw))
    head, pixels, _pl, _r = jpeg_probe(exe, path2)
    check(head[8] == "17" and head[9] == "9" and len(pixels) == 17 * 9,
          "DNL-defined height decodes", str(head))
    # Lossless SOF3 via a from-spec Python encoder.
    for predictor in range(8):
        for precision, scale in ((8, 1), (12, 16), (16, 128)):
            planes_in = [
                [[((x * 37 + y * 11) % 256) * scale for x in range(13)]
                 for y in range(7)],
                [[((x * 3 + y * 53) % 256) * scale for x in range(13)]
                 for y in range(7)],
                [[((x * x + y * 7) % 256) * scale for x in range(13)]
                 for y in range(7)],
            ]
            data = encode_lossless(planes_in, precision, predictor,
                                   point_transform=0, restart=0)
            path3 = tmp / f"lossless{predictor}_{precision}.jpg"
            path3.write_bytes(data)
            head, _pixels, planes, _r = jpeg_probe(exe, path3)
            flat = [v for plane in planes_in for row in plane for v in row]
            check(planes == flat and head[11] == str(precision),
                  f"lossless predictor {predictor} precision {precision} exact planes",
                  f"head={head} planes[:8]={planes[:8]} want[:8]={flat[:8]}")
    # Point transform + restart markers + grayscale.
    plane = [[(x * 19 + y * 29) % 256 for x in range(21)] for y in range(5)]
    data = encode_lossless([plane], 8, 4, point_transform=2, restart=10)
    path4 = tmp / "lossless_pt.jpg"
    path4.write_bytes(data)
    head, _pixels, planes, _r = jpeg_probe(exe, path4)
    flat = [(v >> 2) << 2 for row in plane for v in row]
    check(planes == flat, "lossless point transform + restart exact",
          f"{planes[:10]} vs {flat[:10]}")
    # ffmpeg ljpeg reference (planes are full-range YCbCr).
    src_png = tmp / "ljpeg_src.png"
    base.save(src_png)
    ljpeg = tmp / "ljpeg.jpg"
    result = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src_png),
         "-c:v", "ljpeg", str(ljpeg)], capture_output=True, text=True)
    if result.returncode == 0:
        head, _pixels, planes, _r = jpeg_probe(exe, ljpeg)
        check(head[8] == "17" and head[9] == "9" and len(planes) == 17 * 9 * 3,
              "ffmpeg ljpeg decodes with raw planes", str(head))


# From-spec lossless JPEG encoder (ITU T.81 Annex H): one
# standard DC Huffman table, interleaved scan, predictors.
DC_COUNTS = [0, 0, 0, 0, 17, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
DC_SYMBOLS = list(range(17))


def _huff_codes(counts, symbols):
    codes = {}
    code = 0
    at = 0
    for length in range(1, 17):
        for _ in range(counts[length - 1]):
            codes[symbols[at]] = (code, length)
            at += 1
            code += 1
        code <<= 1
    return codes


def encode_lossless(planes, precision, predictor, point_transform=0,
                    restart=0):
    height = len(planes[0])
    width = len(planes[0][0])
    components = len(planes)
    codes = _huff_codes(DC_COUNTS, DC_SYMBOLS)
    out = bytearray(b"\xff\xd8")
    dht = bytes([0x00]) + bytes(DC_COUNTS) + bytes(DC_SYMBOLS)
    out += b"\xff\xc4" + struct.pack(">H", len(dht) + 2) + dht
    if restart:
        out += b"\xff\xdd\x00\x04" + struct.pack(">H", restart)
    sof = bytes([precision]) + struct.pack(">HHB", height, width, components)
    for c in range(components):
        sof += bytes([c + 1, 0x11, 0])
    out += b"\xff\xc3" + struct.pack(">H", len(sof) + 2) + sof
    sos = bytes([components])
    for c in range(components):
        sos += bytes([c + 1, 0x00])
    sos += bytes([predictor, 0, point_transform])
    out += b"\xff\xda" + struct.pack(">H", len(sos) + 2) + sos
    bits = []

    def put(code, length):
        for i in range(length - 1, -1, -1):
            bits.append((code >> i) & 1)

    def flush(final=False):
        nonlocal bits
        data = bytearray()
        while len(bits) >= 8 or (final and bits):
            while len(bits) < 8:
                bits.append(1)
            byte = 0
            for bit in bits[:8]:
                byte = (byte << 1) | bit
            bits = bits[8:]
            data.append(byte)
            if byte == 0xFF:
                data.append(0)
        return data

    initial = 1 << (precision - point_transform - 1)
    units = 0
    reset = True
    reset_row = -1
    first_unit = True
    for y in range(height):
        for x in range(width):
            if restart and units > 0 and units % restart == 0:
                out += flush(final=True)
                out += bytes([0xFF, 0xD0 + ((units // restart - 1) % 8)])
                reset = True
                reset_row = y
                first_unit = True
            for c in range(components):
                sample = planes[c][y][x] >> point_transform
                if predictor == 0:
                    px = 0
                elif first_unit:
                    px = initial
                elif y == 0 or (reset and y == reset_row):
                    px = initial if x == 0 else \
                        planes[c][y][x - 1] >> point_transform
                elif x == 0:
                    px = planes[c][y - 1][x] >> point_transform
                else:
                    ra = planes[c][y][x - 1] >> point_transform
                    rb = planes[c][y - 1][x] >> point_transform
                    rc = planes[c][y - 1][x - 1] >> point_transform
                    px = [0, ra, rb, rc, ra + rb - rc,
                          ra + ((rb - rc) >> 1),
                          rb + ((ra - rc) >> 1),
                          (ra + rb) >> 1][predictor]
                # Annex H: differences are modulo 2^precision;
                # SSSS=16 is the single value 32768 with no
                # additional bits (Table H.2).
                modulus = 1 << (precision - point_transform)
                diff = (sample - px) % modulus
                if diff >= modulus >> 1:
                    diff -= modulus
                if diff == -32768:
                    category = 16
                else:
                    category = 0
                    while not (-(2 ** category - 1) <= diff
                               <= 2 ** category - 1):
                        category += 1
                code, length = codes[category]
                put(code, length)
                if category and category < 16:
                    value = diff if diff >= 0 else diff + (1 << category) - 1
                    put(value, category)
            first_unit = False
            units += 1
        if reset and y == reset_row:
            reset = False
    out += flush(final=True)
    out += b"\xff\xd9"
    return bytes(out)


# ---------------------------------------------------------------- TLS
TLS_CLIENT_SRC = f"""
import "{ROOT}/std/tls.yev";
fn parse_port(text: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < text.len() {{
        value = value * 10 + text.byte_at(i) - 48;
        i += 1;
    }}
    return value;
}}
fn split_csv(text: &String) -> List<String> {{
    var out: List<String> = [];
    var start = 0;
    var i = 0;
    while i <= text.len() {{
        if i == text.len() || text.byte_at(i) == 44 {{
            if i > start {{ out.push(text.slice(start, i)); }}
            start = i + 1;
        }}
        i += 1;
    }}
    return out;
}}
fn main() -> Int {{
    // args: port sni ca_pem alpn_csv session_in session_out
    let ca = match read_file(&arg(3)) {{ Ok(c) => c, Err(e) => "" }};
    var config = tls_client_config(&ca, &"");
    config.alpn_list = split_csv(&arg(4));
    if arg(5).len() > 0 {{
        config.session = match read_file(&arg(5)) {{
            Ok(c) => c, Err(e) => ""
        }};
    }}
    var result = tls_connect_config(&"127.0.0.1",
        parse_port(&arg(1)), &arg(2), &config);
    var client = match result {{
        Ok(c) => c,
        Err(reason) => {{
            println("TLS FAILED: " + reason);
            return 1;
        }}
    }};
    println("CONNECTED alpn=" + tls_negotiated_alpn(&client)
        + " version=" + tls_version_name(&client)
        + " resumed=" + to_string(tls_resumed(&client)));
    if !tls_send(&mut client, &"ping\\n") {{
        println("TLS FAILED: send");
        return 1;
    }}
    var received = "";
    var rounds = 0;
    while rounds < 20 && received.len() < 5 {{
        let chunk = tls_recv(&mut client);
        if chunk.len() == 0 {{ break; }}
        received = received + chunk;
        rounds += 1;
    }}
    print("ECHO:" + received);
    if arg(6).len() > 0 {{
        // NewSessionTicket may arrive after the echo; give
        // the record layer a chance to surface it.
        var tries = 0;
        while tls_export_session(&client).len() == 0 && tries < 20 {{
            let chunk = tls_recv(&mut client);
            if chunk.len() > 0 {{ received = received + chunk; }}
            tries += 1;
        }}
        write_file(&arg(6), &tls_export_session(&client));
    }}
    tls_close(&mut client);
    if &received == &"ping\\n" || received.len() >= 5 {{
        println("CLIENT OK");
        return 0;
    }}
    println("TLS FAILED: bad echo");
    return 1;
}}
"""

TLS_SERVER_SRC = f"""
import "{ROOT}/std/tls.yev";
fn parse_port(text: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < text.len() {{
        value = value * 10 + text.byte_at(i) - 48;
        i += 1;
    }}
    return value;
}}
fn split_csv(text: &String) -> List<String> {{
    var out: List<String> = [];
    var start = 0;
    var i = 0;
    while i <= text.len() {{
        if i == text.len() || text.byte_at(i) == 44 {{
            if i > start {{ out.push(text.slice(start, i)); }}
            start = i + 1;
        }}
        i += 1;
    }}
    return out;
}}
fn read_or_empty(path: &String) -> String {{
    if path.len() == 0 {{ return ""; }}
    return match read_file(path) {{ Ok(c) => c, Err(e) => "" }};
}}
fn serve_one(port: Int, config: &TlsServerConfig) -> Unit {{
    var result = tls_accept_port_config(port, config);
    var conn = match result {{
        Ok(c) => c,
        Err(reason) => {{
            println("ACCEPT FAILED: " + reason);
            return;
        }}
    }};
    println("ACCEPTED alpn=" + tls_negotiated_alpn(&conn)
        + " version=" + tls_version_name(&conn)
        + " resumed=" + to_string(tls_resumed(&conn)));
    var rounds = 0;
    while rounds < 100 {{
        let chunk = tls_recv(&mut conn);
        if chunk.len() == 0 {{ break; }}
        if !tls_send(&mut conn, &chunk) {{ break; }}
        rounds += 1;
    }}
    tls_close(&mut conn);
    println("SERVED");
}}
fn main() -> Int {{
    // args: port chain key alpn_csv sni_name sni_chain sni_key
    //       require_sni ticket_key old_keys_csv count
    var config = tls_server_config(&read_or_empty(&arg(2)),
        &read_or_empty(&arg(3)), &"");
    config.alpn_list = split_csv(&arg(4));
    if arg(5).len() > 0 {{
        config.sni_certs = [TlsSniCert {{
            name: arg(5),
            cert_chain_pem: read_or_empty(&arg(6)),
            private_key_pem: read_or_empty(&arg(7))
        }}];
    }}
    config.require_sni_match = arg(8) == "1";
    config.ticket_key = arg(9);
    config.ticket_keys_old = split_csv(&arg(10));
    let count = parse_port(&arg(11));
    var done = 0;
    while done < count {{
        println("LISTENING");
        serve_one(parse_port(&arg(1)), &config);
        done += 1;
    }}
    println("SERVER DONE");
    return 0;
}}
"""


def openssl(*args, cwd):
    result = subprocess.run(["openssl", *args], cwd=cwd,
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"openssl {args}: {result.stderr}")


def make_ca(tmp, name, digest, ec=False):
    key = tmp / f"{name}_key.pem"
    cert = tmp / f"{name}.pem"
    if ec:
        openssl("ecparam", "-genkey", "-name", "prime256v1",
                "-noout", "-out", str(key), cwd=tmp)
    else:
        openssl("genrsa", "-out", str(key), "2048", cwd=tmp)
    openssl("req", "-new", "-x509", "-key", str(key), "-out", str(cert),
            "-days", "2", f"-{digest}", "-subj", f"/CN={name}",
            "-addext", "basicConstraints=critical,CA:TRUE", cwd=tmp)
    return cert, key


def make_leaf(tmp, name, ca_cert, ca_key, digest, san, ec=False,
              pss_salt=None):
    key = tmp / f"{name}_key.pem"
    csr = tmp / f"{name}.csr"
    cert = tmp / f"{name}.pem"
    if ec:
        openssl("ecparam", "-genkey", "-name", "prime256v1",
                "-noout", "-out", str(key), cwd=tmp)
    else:
        openssl("genrsa", "-out", str(key), "2048", cwd=tmp)
    openssl("req", "-new", "-key", str(key), "-out", str(csr),
            "-subj", f"/CN={san}", cwd=tmp)
    args = ["x509", "-req", "-in", str(csr), "-CA", str(ca_cert),
            "-CAkey", str(ca_key), "-CAcreateserial", "-out", str(cert),
            "-days", "2", f"-{digest}",
            "-extfile", "/dev/stdin"]
    if pss_salt:
        args += ["-sigopt", "rsa_padding_mode:pss",
                 "-sigopt", f"rsa_pss_saltlen:{pss_salt}"]
    result = subprocess.run(["openssl", *args], cwd=tmp,
                            input=f"subjectAltName=DNS:{san}\n",
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"openssl leaf {name}: {result.stderr}")
    chain = tmp / f"{name}_chain.pem"
    chain.write_text(cert.read_text() + ca_cert.read_text())
    return cert, key, chain


def py_tls_server(cert, key, alpn=None, max_version=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(cert), str(key))
    if alpn:
        ctx.set_alpn_protocols(alpn)
    if max_version:
        ctx.maximum_version = max_version
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    state = {}

    def serve():
        try:
            conn, _ = listener.accept()
            with ctx.wrap_socket(conn, server_side=True) as tls:
                state["alpn"] = tls.selected_alpn_protocol()
                state["version"] = tls.version()
                data = tls.recv(1024)
                if data:
                    tls.sendall(data)
                time.sleep(0.2)
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
        finally:
            listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return port, thread, state


def test_tls(tmp):
    client_exe = build(TLS_CLIENT_SRC, tmp, "tls2_client")
    server_exe = build(TLS_SERVER_SRC, tmp, "tls2_server")
    ca, ca_key = make_ca(tmp, "ca384", "sha384")
    leaf, leaf_key, chain = make_leaf(tmp, "leaf512", ca, ca_key,
                                      "sha512", "localhost")
    ec_ca, ec_ca_key = make_ca(tmp, "ecca", "sha384", ec=True)
    ec_leaf, ec_leaf_key, ec_chain = make_leaf(
        tmp, "ecleaf", ec_ca, ec_ca_key, "sha384", "localhost", ec=True)
    pss_leaf, pss_leaf_key, pss_chain = make_leaf(
        tmp, "pssleaf", ca, ca_key, "sha384", "localhost", pss_salt=48)
    other_ca, _ = make_ca(tmp, "otherca", "sha256")

    # SHA-384 CA + SHA-512 leaf, multi-ALPN offered, server picks 2nd.
    port, thread, state = py_tls_server(chain, leaf_key, ["http/1.1"])
    result = run(client_exe, [str(port), "localhost", str(ca),
                              "h2,http/1.1", "", ""], timeout=90)
    thread.join(10)
    check("CONNECTED alpn=http/1.1" in result.stdout
          and "CLIENT OK" in result.stdout,
          "TLS1.3 SHA-384 CA/SHA-512 leaf + multi-ALPN vs Python ssl",
          result.stdout + result.stderr)
    # ECDSA SHA-384 chain.
    port, thread, state = py_tls_server(ec_chain, ec_leaf_key)
    result = run(client_exe, [str(port), "localhost", str(ec_ca),
                              "", "", ""], timeout=90)
    thread.join(10)
    check("CLIENT OK" in result.stdout,
          "TLS1.3 ECDSA SHA-384 chain vs Python ssl", result.stdout)
    # RSA-PSS SHA-384 signed leaf.
    port, thread, state = py_tls_server(pss_chain, pss_leaf_key)
    result = run(client_exe, [str(port), "localhost", str(ca),
                              "", "", ""], timeout=90)
    thread.join(10)
    check("CLIENT OK" in result.stdout,
          "TLS1.3 RSA-PSS SHA-384 signed leaf vs Python ssl", result.stdout)
    # Mandatory verification: wrong CA and wrong hostname fail.
    port, thread, state = py_tls_server(chain, leaf_key)
    result = run(client_exe, [str(port), "localhost", str(other_ca),
                              "", "", ""], timeout=90)
    thread.join(10)
    check(result.returncode != 0 and "TLS FAILED" in result.stdout,
          "wrong CA still rejected (mandatory verification)", result.stdout)
    port, thread, state = py_tls_server(chain, leaf_key)
    result = run(client_exe, [str(port), "wrong.example", str(ca),
                              "", "", ""], timeout=90)
    thread.join(10)
    check(result.returncode != 0 and "TLS FAILED" in result.stdout,
          "wrong hostname still rejected (mandatory verification)",
          result.stdout)
    # TLS 1.2 with SHA-512 chain (PKCS1 SHA-384/512 schemes).
    port, thread, state = py_tls_server(
        chain, leaf_key, max_version=ssl.TLSVersion.TLSv1_2)
    result = run(client_exe, [str(port), "localhost", str(ca),
                              "", "", ""], timeout=90)
    thread.join(10)
    check("version=TLSv1.2" in result.stdout and "CLIENT OK" in result.stdout,
          "TLS1.2 SHA-512 chain vs Python ssl", result.stdout)

    # YEV server: ALPN server preference + SNI exact/wildcard/require.
    sni_leaf, sni_key, sni_chain = make_leaf(
        tmp, "snileaf", ca, ca_key, "sha384", "other.example")
    wild_leaf, wild_key, wild_chain = make_leaf(
        tmp, "wildleaf", ca, ca_key, "sha384", "*.wild.example")

    def yev_server(count, sni_name="", sni_chain_p="", sni_key_p="",
                   require="0", ticket="", old=""):
        port = free_port()
        proc = subprocess.Popen(
            [str(server_exe), str(port), str(chain), str(leaf_key),
             "h2,http/1.1", sni_name, sni_chain_p, sni_key_p,
             require, ticket, old, str(count)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(0.6)
        return port, proc

    def py_client(port, sni, alpn=None):
        ctx = ssl.create_default_context(cafile=str(ca))
        if alpn:
            ctx.set_alpn_protocols(alpn)
        with socket.create_connection(("127.0.0.1", port), timeout=15) as raw:
            with ctx.wrap_socket(raw, server_hostname=sni) as tls:
                tls.sendall(b"ping\n")
                data = tls.recv(1024)
                return tls.selected_alpn_protocol(), tls.getpeercert(), data

    port, proc = yev_server(1)
    alpn, _cert, data = py_client(port, "localhost",
                                  ["http/1.1", "h2"])
    out, _ = proc.communicate(timeout=30)
    check(alpn == "h2" and data == b"ping\n",
          "YEV server ALPN server-preference vs Python ssl", out)

    port, proc = yev_server(1, "other.example", str(sni_chain),
                            str(sni_key))
    _alpn, cert, data = py_client(port, "other.example")
    out, _ = proc.communicate(timeout=30)
    sans = [v for k, v in cert.get("subjectAltName", [])]
    check("other.example" in sans and data == b"ping\n",
          "YEV server SNI exact certificate selection", f"{sans} {out}")

    port, proc = yev_server(1, "*.wild.example", str(wild_chain),
                            str(wild_key))
    _alpn, cert, data = py_client(port, "a.wild.example")
    out, _ = proc.communicate(timeout=30)
    sans = [v for k, v in cert.get("subjectAltName", [])]
    check("*.wild.example" in sans and data == b"ping\n",
          "YEV server SNI wildcard certificate selection", f"{sans} {out}")

    port, proc = yev_server(1, "other.example", str(sni_chain),
                            str(sni_key), require="1")
    rejected = False
    try:
        py_client(port, "unknown.example")
    except (ssl.SSLError, ConnectionError, socket.timeout):
        rejected = True
    out, _ = proc.communicate(timeout=30)
    check(rejected and "ACCEPT FAILED" in out,
          "require_sni_match rejects unknown SNI", out)

    # Ticket-key rotation: issue under old key, resume with
    # old key in ticket_keys_old, then no resume without it.
    session_file = tmp / "session.txt"
    port, proc = yev_server(1, ticket="old-ticket-key-0123456789ab")
    result = run(client_exe, [str(port), "localhost", str(ca), "", "",
                              str(session_file)], timeout=90)
    out, _ = proc.communicate(timeout=30)
    check("CLIENT OK" in result.stdout
          and session_file.exists() and session_file.stat().st_size > 0,
          "ticket issued under old key exported", result.stdout + out)
    port, proc = yev_server(1, ticket="new-ticket-key-0123456789ab",
                            old="old-ticket-key-0123456789ab")
    result = run(client_exe, [str(port), "localhost", str(ca), "",
                              str(session_file), ""], timeout=90)
    out, _ = proc.communicate(timeout=30)
    check("resumed=true" in result.stdout and "CLIENT OK" in result.stdout,
          "ticket resumes after rotation via ticket_keys_old",
          result.stdout + out)
    port, proc = yev_server(1, ticket="new-ticket-key-0123456789ab")
    result = run(client_exe, [str(port), "localhost", str(ca), "",
                              str(session_file), ""], timeout=90)
    out, _ = proc.communicate(timeout=30)
    check("resumed=false" in result.stdout and "CLIENT OK" in result.stdout,
          "ticket does not resume once old key retired (full handshake)",
          result.stdout + out)


# ---------------------------------------------------------------- LSP
class Lsp:
    def __init__(self):
        self.p = subprocess.Popen([str(YEVC), "lsp"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        self.next_id = 0

    def send(self, obj):
        body = json.dumps(obj).encode()
        self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.p.stdin.flush()

    def read(self):
        headers = {}
        while True:
            line = self.p.stdout.readline().decode().strip()
            if not line:
                break
            key, value = line.split(":", 1)
            headers[key.strip()] = value.strip()
        return json.loads(self.p.stdout.read(int(headers["Content-Length"])))

    def request(self, method, params=None):
        self.next_id += 1
        rid = self.next_id
        self.send({"jsonrpc": "2.0", "id": rid, "method": method,
                   "params": params or {}})
        while True:
            msg = self.read()
            if msg.get("id") == rid:
                return msg

    def notify(self, method, params=None):
        self.send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def open_doc(self, uri, text):
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "yev", "version": 1, "text": text}})


def test_lsp(tmp):
    ws = tmp / "ws"
    ws.mkdir()
    lib = "fn triple(n: Int) -> Int {\n    return n * 3;\n}\n"
    main = ('import "lib.yev";\nfn main() -> Int {\n'
            "    println(triple(2) + triple(3));\n    return 0;\n}\n")
    other = ("fn triple(n: Int) -> Int {\n    return n + 100;\n}\n"
             "fn use_it() -> Int {\n    return triple(1);\n}\n")
    shadow = ('import "lib.yev";\nfn triple(n: Int) -> Int {\n'
              "    return n + 7;\n}\nfn use_it() -> Int {\n"
              "    return triple(1);\n}\n")
    for name, text in (("lib.yev", lib), ("main.yev", main),
                       ("other.yev", other), ("shadow.yev", shadow)):
        (ws / name).write_text(text)
    lsp = Lsp()
    init = lsp.request("initialize", {
        "processId": None, "rootUri": ws.as_uri(),
        "capabilities": {}})
    caps = init.get("result", {}).get("capabilities", {})
    check(caps.get("documentRangeFormattingProvider") is True,
          "LSP advertises range formatting", str(caps))
    check(caps.get("selectionRangeProvider") is True,
          "LSP advertises selection ranges", str(caps))
    lsp.notify("initialized", {})
    for name, text in (("lib.yev", lib), ("main.yev", main)):
        lsp.open_doc((ws / name).as_uri(), text)
    lib_uri = (ws / "lib.yev").as_uri()
    pos = {"line": 0, "character": 4}
    refs = lsp.request("textDocument/references", {
        "textDocument": {"uri": lib_uri}, "position": pos,
        "context": {"includeDeclaration": True}}).get("result") or []
    ref_uris = sorted({r["uri"].rsplit("/", 1)[-1] for r in refs})
    check(ref_uris == ["lib.yev", "main.yev"] and len(refs) == 3,
          "LSP cross-file references (importer only, no shadow/other)",
          str(refs))
    prep = lsp.request("textDocument/prepareRename", {
        "textDocument": {"uri": lib_uri}, "position": pos})
    check("result" in prep and prep["result"],
          "LSP prepareRename allows cross-file rename", str(prep))
    rename = lsp.request("textDocument/rename", {
        "textDocument": {"uri": lib_uri}, "position": pos,
        "newName": "treble"}).get("result") or {}
    changes = rename.get("changes", {})
    change_uris = sorted({u.rsplit("/", 1)[-1] for u in changes})
    total_edits = sum(len(v) for v in changes.values())
    check(change_uris == ["lib.yev", "main.yev"] and total_edits == 3
          and all(e["newText"] == "treble"
                  for v in changes.values() for e in v),
          "LSP cross-file rename edits declaring + importing files",
          str(rename))
    # Range formatting touches only the requested lines.
    messy = ("fn a() -> Int {\nreturn 1;\n}\n"
             "fn b() -> Int {\nreturn 2;\n}\n")
    messy_uri = (ws / "messy.yev").as_uri()
    (ws / "messy.yev").write_text(messy)
    lsp.open_doc(messy_uri, messy)
    edits = lsp.request("textDocument/rangeFormatting", {
        "textDocument": {"uri": messy_uri},
        "range": {"start": {"line": 0, "character": 0},
                  "end": {"line": 2, "character": 1}},
        "options": {"tabSize": 4, "insertSpaces": True}}).get("result") or []
    lines = messy.split("\n")

    def offset(p):
        return sum(len(l) + 1 for l in lines[:p["line"]]) + p["character"]

    text = messy
    for edit in sorted(edits, key=lambda e: offset(e["range"]["start"]),
                       reverse=True):
        text = (text[:offset(edit["range"]["start"])] + edit["newText"]
                + text[offset(edit["range"]["end"]):])
    check("    return 1;" in text and "\nreturn 2;\n" in text,
          "LSP range formatting reformats only selected lines",
          f"edits={edits} text={text!r}")
    # Selection ranges nest word < line/block < document.
    sel = lsp.request("textDocument/selectionRange", {
        "textDocument": {"uri": lib_uri},
        "positions": [{"line": 1, "character": 13}]}).get("result") or []
    depth = 0
    node = sel[0] if sel else None
    spans = []
    while node:
        r = node["range"]
        spans.append((r["start"]["line"], r["start"]["character"],
                      r["end"]["line"], r["end"]["character"]))
        depth += 1
        node = node.get("parent")
    nested = all(
        (a[0], a[1]) >= (b[0], b[1]) and (a[2], a[3]) <= (b[2], b[3])
        for a, b in zip(spans, spans[1:]))
    check(depth >= 3 and nested,
          "LSP selection ranges nest outward", str(spans))
    lsp.request("shutdown")
    lsp.notify("exit")
    lsp.p.wait(timeout=10)


# ---------------------------------------------------------------- Studio
def test_studio(tmp):
    import urllib.request
    import urllib.error
    studio = ROOT / "studio" / "target" / "release" / "yev-studio"
    if not studio.exists():
        studio = ROOT / "studio" / "target" / "debug" / "yev-studio"
    if not studio.exists():
        check(False, "studio binary built (cargo build in studio/)")
        return
    port = free_port()
    proc = subprocess.Popen(
        [str(studio), "serve", "--host", "127.0.0.1", "--port", str(port),
         "--yevc", str(YEVC)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                with urllib.request.urlopen(base + "/api/health",
                                            timeout=2) as resp:
                    if resp.status == 200:
                        break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)

        def post(path, payload, headers=None):
            req = urllib.request.Request(
                base + path, data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json",
                         **(headers or {})}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read() or b"{}")

        manifest = ('[package]\nname = "demo"\n\n[dependencies]\n'
                    'alpha = "1.2.0"\n'
                    'beta = { version = "0.3.1", license = "MIT" }\n')
        lock = ('[[package]]\nname = "alpha"\nversion = "1.2.0"\n'
                'source = "registry"\nlicense = "Apache-2.0"\n'
                'checksum = "abc123"\n\n'
                '[[package]]\nname = "gamma"\nversion = "2.0.0"\n'
                'license = "BSD-3-Clause"\n')
        status, data = post("/api/packages",
                            {"manifest": manifest, "lock": lock})
        pkgs = {p["name"]: p for p in data.get("packages", [])}
        check(status == 200 and pkgs.get("alpha", {}).get("license")
              == "Apache-2.0"
              and pkgs.get("alpha", {}).get("checksum") == "abc123"
              and pkgs.get("alpha", {}).get("direct") is True
              and pkgs.get("beta", {}).get("version") == "0.3.1"
              and pkgs.get("gamma", {}).get("direct") is False,
              "Studio package viewer merges manifest + lock",
              f"{status} {data}")
        source = ('fn main() -> Int {\n'
                  '    ui_add_panel(app, 0, 0, 400, 300, "root");\n'
                  '    ui_add_label(app, 16, 16, 200, 24, "مرحبا");\n'
                  '    ui_add_button(app, 16, 56, 120, 36, "OK");\n'
                  '    ui_add_slider(app, x, 104, 200, 24, 0, 100);\n'
                  '    return 0;\n}\n')
        status, data = post("/api/preview", {"source": source})
        widgets = data.get("widgets", [])
        kinds = [w["kind"] for w in widgets]
        check(status == 200 and kinds == ["panel", "label", "button",
                                          "slider"]
              and widgets[1]["text"] == "مرحبا"
              and widgets[2]["w"] == 120
              and widgets[3]["x"] is None,
              "Studio UI preview extracts literal widgets, dynamic as null",
              f"{status} {data}")
        # CSRF guard still applies to the new routes.
        status, _data = post("/api/packages", {"manifest": manifest},
                             headers={"Origin": "https://evil.example"})
        check(status in (401, 403),
              "Studio packages route keeps CSRF/origin guard", str(status))
        status, _data = post("/api/preview", {"source": source},
                             headers={"Origin": "https://evil.example"})
        check(status in (401, 403),
              "Studio preview route keeps CSRF/origin guard", str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_example(tmp):
    exe = tmp / "stage2_example"
    result = subprocess.run(
        [str(YEVC), "build", str(ROOT / "examples" / "stage2_closure.yev"),
         "-o", str(exe)], capture_output=True, text=True, timeout=300)
    check(result.returncode == 0, "outside trial example builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    result = run(exe, timeout=60)
    check(result.stdout.splitlines()[:2] == ["120", "2"]
          and result.stdout.strip().endswith("50"),
          "outside trial example output", result.stdout + result.stderr)


def main() -> int:
    if not YEVC.exists():
        print("build first: cargo build --release")
        return 2
    with tempfile.TemporaryDirectory(prefix="yev-stage2-", dir=_check_tmp_parent()) as td:
        tmp = Path(td)
        test_generators_actors(tmp)
        test_jpeg(tmp)
        test_tls(tmp)
        test_lsp(tmp)
        test_studio(tmp)
        test_example(tmp)
    print(f"closure stage2: {CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    print("CHECK CLOSURE STAGE2 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
