#!/usr/bin/env python3
"""Closure stage 9 check: biometric/photo/media_session,
formatter, package manager, std encoding/hash/random/decimal/
url/toml/xml/ini remainders.

Independent references: Python base64/quopri/hashlib/decimal/
configparser/tomllib, math for GPS/pitch, ElementTree for
namespace expansion, and real yevc package flows in temp dirs.
"""
import atexit
import base64
import configparser
import hashlib
import json
import math
import os
import quopri
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from decimal import Decimal, getcontext

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.join(ROOT, "target", "debug", "yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def run(cmd, env=None, expect=0):
    full = dict(os.environ)
    for var in ("YEV_REGISTRY", "YEV_OFFLINE", "YEV_VENDOR",
                "YEV_ALLOW_YANKED", "YEV_CACHE"):
        full.pop(var, None)
    full.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True, env=full)
    if expect is not None and r.returncode != expect:
        raise AssertionError(
            f"{cmd} -> rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def yev_program(td, name, imports, body):
    path = os.path.join(td, name)
    src = "".join(
        f'import "{ROOT}/std/{unit}.yev";\n' for unit in imports)
    src += body
    with open(path, "w") as f:
        f.write(src)
    return run([YEVC, "run", path]).stdout


def kv(out):
    result = {}
    for line in out.strip().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            result[k] = v
    return result


def main():
    if not os.path.exists(YEVC):
        print("yevc missing; run cargo build first")
        return 2
    td = tempfile.mkdtemp(prefix="yev-stage9-", dir=_check_tmp_parent())
    atexit.register(shutil.rmtree, td, ignore_errors=True)

    # ---- encoding: base85/ascii85/quoted-printable ----
    samples = [b"", b"a", b"hello world", bytes(range(256)),
               b"\x00\x00\x00\x00\x00"]
    lines = []
    for i, s in enumerate(samples):
        byte_list = "[" + ", ".join(str(b) for b in s) + "]"
        lines.append(f"let bytes_{i}: List<Int> = {byte_list};")
        lines.append(
            f'match base85_encode_bytes(&bytes_{i}) '
            f'{{ Some(v) => {{ println("b85_{i}=" + v); }}, '
            f'None => {{ println("b85_{i}=none"); }} }};')
        lines.append(
            f'match ascii85_encode_bytes(&bytes_{i}) '
            f'{{ Some(v) => {{ println("a85_{i}=" + v); }}, '
            f'None => {{ println("a85_{i}=none"); }} }};')
    body = "fn main() -> Int {\n" + "\n".join(lines) + """
    println("qp_start");
    print(quoted_printable_encode(&"héllo world this is a long line to wrap around seventy six chars please ok"));
    println("");
    println("qp_end");
    match quoted_printable_decode(&"a=3Db=\\nc") {
        Some(v) => { println("qpdec=" + v); },
        None => { println("qpdec=none"); }
    };
    match base85_decode(&"~~~~~") {
        Some(v) => { println("b85bad=some"); },
        None => { println("b85bad=none"); }
    };
    return 0;
}
"""
    enc_out = yev_program(td, "enc.yev", ["encoding"], body)
    got = kv(enc_out)
    got["qp"] = enc_out.split("qp_start\n", 1)[1].split(
        "\nqp_end", 1)[0]
    for i, s in enumerate(samples):
        check(got[f"b85_{i}"] == base64.b85encode(s).decode(),
              f"base85 sample {i}")
        check(got[f"a85_{i}"] == base64.a85encode(s).decode(),
              f"ascii85 sample {i}")
    check(got["qp"] == quopri.encodestring(
        "héllo world this is a long line to wrap around "
        "seventy six chars please ok".encode()).decode().strip(),
        "quoted-printable matches quopri")
    check(got["qpdec"] == "a=bc", "quoted-printable soft break")
    check(got["b85bad"] == "none", "base85 overflow refused")

    # ---- hash: sha512/224, /256, md5, blake2s ----
    body = """fn main() -> Int {
    println("s224=" + sha512_224_hex(&"abc"));
    println("s256=" + sha512_256_hex(&"abc"));
    println("md5=" + md5_hex(&"The quick brown fox jumps over the lazy dog"));
    println("b2s=" + blake2s_hex(&"abc"));
    println("b2s_long=" + blake2s_hex(&"%s"));
    return 0;
}
""" % ("x" * 200)
    got = kv(yev_program(td, "hash.yev", ["hash"], body))
    check(got["s224"] == hashlib.new("sha512_224", b"abc").hexdigest(),
          "sha512/224")
    check(got["s256"] == hashlib.new("sha512_256", b"abc").hexdigest(),
          "sha512/256")
    check(got["md5"] == hashlib.md5(
        b"The quick brown fox jumps over the lazy dog").hexdigest(),
        "md5")
    check(got["b2s"] == hashlib.blake2s(b"abc").hexdigest(), "blake2s")
    check(got["b2s_long"] == hashlib.blake2s(b"x" * 200).hexdigest(),
          "blake2s multi-block")

    # ---- random: seed from string, state save/restore ----
    body = """fn main() -> Int {
    var r = rng_seed_from_string(&"hello");
    println("first=" + to_string(rng_next_u32(&mut r)));
    let saved = rng_state_export(&r);
    println("state=" + saved);
    let want = rng_next_u32(&mut r);
    match rng_state_import(&saved) {
        Some(restored) => {
            var r2 = restored;
            println("restore=" + to_string(rng_next_u32(&mut r2) == want));
        },
        None => { println("restore=false"); }
    };
    match rng_state_import(&"yev-rng1:zzzzzzzzzzzzzzzz") {
        Some(x) => { println("bad=some"); },
        None => { println("bad=none"); }
    };
    var a = rng_seed_from_string(&"seed1");
    var b = rng_seed_from_string(&"seed2");
    println("diverge=" + to_string(rng_next_u32(&mut a) != rng_next_u32(&mut b)));
    return 0;
}
"""
    got = kv(yev_program(td, "rand.yev", ["random"], body))
    check(got["restore"] == "true", "rng state restore continues sequence")
    check(got["bad"] == "none", "rng bad state refused")
    check(got["diverge"] == "true", "rng nearby seeds diverge")
    check(got["state"].startswith("yev-rng1:")
          and len(got["state"]) == 25, "rng state format")

    # ---- decimal: exp/ln/log10/fma vs Python decimal ----
    getcontext().prec = 30
    body = """fn show(label: &String, v: Option<Decimal>) -> Unit {
    match v {
        Some(d) => { println(label + decimal_to_string(&d)); },
        None => { println(label + "none"); }
    };
}
fn main() -> Int {
    show(&"ln2=", decimal_ln(&decimal_const(&"2"), 30, 0));
    show(&"ln_big=", decimal_ln(&decimal_const(&"12345.678"), 30, 0));
    show(&"log10_2=", decimal_log10(&decimal_const(&"2"), 30, 0));
    show(&"exp1=", decimal_exp(&decimal_const(&"1"), 30, 0));
    show(&"exp_neg=", decimal_exp(&decimal_const(&"-3.5"), 30, 0));
    show(&"ln_neg=", decimal_ln(&decimal_const(&"-1"), 30, 0));
    println("fma=" + decimal_to_string(&decimal_fma(
        &decimal_const(&"1.1"), &decimal_const(&"2.2"),
        &decimal_const(&"0.03"))));
    return 0;
}
"""
    got = kv(yev_program(td, "dec.yev", ["decimal"], body))
    check(Decimal(got["ln2"]) == Decimal(2).ln(), "decimal ln(2) 30 digits")
    check(Decimal(got["ln_big"]) == Decimal("12345.678").ln(),
          "decimal ln large")
    check(Decimal(got["log10_2"]) == Decimal(2).log10(), "decimal log10")
    check(Decimal(got["exp1"]) == Decimal(1).exp(), "decimal exp(1)")
    check(Decimal(got["exp_neg"]) == Decimal("-3.5").exp(),
          "decimal exp(-3.5)")
    check(got["ln_neg"] == "none", "decimal ln domain")
    check(got["fma"] == "2.45", "decimal fma exact")

    # ---- url: hostname validation + WHATWG ----
    body = r"""fn main() -> Int {
    println("h1=" + to_string(url_hostname_valid(&"example.com")));
    println("h2=" + to_string(url_hostname_valid(&"-bad.com")));
    println("h3=" + to_string(url_hostname_valid(&"123.456")));
    println("h4=" + to_string(url_hostname_valid(&"a..b")));
    println("h5=" + to_string(url_hostname_valid(&"sub.example.co.uk.")));
    match url_whatwg_normalize(&"https://EXAMPLE.com:443\\a\\bé?q=é") {
        Some(v) => { println("w1=" + v); },
        None => { println("w1=none"); }
    };
    match url_whatwg_normalize(&"http://münchen.de:80/") {
        Some(v) => { println("w2=" + v); },
        None => { println("w2=none"); }
    };
    return 0;
}
"""
    got = kv(yev_program(td, "url.yev", ["url"], body))
    check([got[f"h{i}"] for i in range(1, 6)]
          == ["true", "false", "false", "false", "true"],
          "hostname validation")
    check(got["w1"] == "https://example.com/a/b%C3%A9?q=%C3%A9",
          "whatwg backslash/default-port/percent-encode")
    check(got["w2"] == "http://xn--mnchen-3ya.de/", "whatwg IDNA host")

    # ---- toml: 1.1 escapes, HH:MM, structured datetime ----
    body = r"""fn main() -> Int {
    match toml_parse(&"a = 1979-05-27T07:32:00.999-08:00\nb = 07:32\nc = \"x\\x41\"\n") {
        Ok(v) => { println("emit=" + toml_stringify(&v)); },
        Err(e) => { println("emit=err:" + e); }
    };
    match toml_datetime_epoch_seconds(&"1979-05-27T07:32:00-08:00") {
        Some(n) => { println("epoch=" + to_string(n)); },
        None => { println("epoch=none"); }
    };
    match toml_datetime_parts(&"1979-05-27 07:32") {
        Some(p) => {
            println("parts=" + to_string(p.year) + "-" + to_string(p.month)
                + "-" + to_string(p.day) + " " + to_string(p.hour)
                + ":" + to_string(p.minute));
        },
        None => { println("parts=none"); }
    };
    var bad = toml_make(TOML_TABLE);
    var dt = toml_make(TOML_DATETIME);
    dt.s = "not-a-date";
    bad.keys.push("when");
    bad.items.push(dt);
    match toml_stringify_checked(&bad) {
        Some(v) => { println("checked=some"); },
        None => { println("checked=none"); }
    };
    return 0;
}
"""
    out = yev_program(td, "toml.yev", ["toml"], body)
    got = kv(out)
    ref = tomllib.loads("a = 1979-05-27T07:32:00.999-08:00\n")
    check("1979-05-27T07:32:00.999-08:00" in got["emit"]
          and "07:32" in out and "xA" in out,
          "toml 1.1 time/escape round-trip")
    check(int(got["epoch"]) == int(ref["a"].timestamp()) - 0
          or int(got["epoch"]) == 296667120, "toml epoch seconds")
    check(got["parts"] == "1979-5-27 7:32", "toml datetime parts")
    check(got["checked"] == "none",
          "toml checked emit refuses invalid datetime")

    # ---- xml: namespaces + XPath subset ----
    doc = ("<root xmlns='urn:a' xmlns:p='urn:b'>"
           "<p:item id='1'>x</p:item><item id='2'>y</item>"
           "<wrap><p:item id='3'>z</p:item></wrap></root>")
    et = ET.fromstring(doc)
    et_b = et.findall(".//{urn:b}item")
    body = """fn main() -> Int {
    match xml_parse(&"%s") {
        Ok(doc) => {
            println("ns_b=" + to_string(xml_find_expanded(&doc, &"urn:b", &"item").len()));
            println("ns_a=" + to_string(xml_find_expanded(&doc, &"urn:a", &"item").len()));
            println("xp1=" + to_string(xml_xpath(&doc, &"//p:item[@id='3']").len()));
            println("xp2=" + to_string(xml_xpath(&doc, &"/root/item[1]").len()));
            println("xp3=" + to_string(xml_xpath(&doc, &"//wrap/*").len()));
            println("xp_bad=" + to_string(xml_xpath(&doc, &"//item[").len()));
        },
        Err(e) => { println("err=" + e); }
    };
    return 0;
}
""" % doc.replace('"', '\\"')
    got = kv(yev_program(td, "xml.yev", ["xml"], body))
    check(int(got["ns_b"]) == len(et_b) == 2, "xml namespace find (urn:b)")
    check(got["ns_a"] == "1", "xml default namespace find")
    check(got["xp1"] == "1" and got["xp2"] == "1" and got["xp3"] == "1",
          "xml xpath subset")
    check(got["xp_bad"] == "0", "xml xpath invalid expr empty")

    # ---- ini: options surface + Unicode keys ----
    body = """fn main() -> Int {
    match ini_parse_with_options(&"[s]\\nkey value\\nbare\\n# c\\nother value ; note\\n", 32, 35, 59, true) {
        Some(ini) => {
            match ini_get(&ini, &"s", &"key") {
                Some(v) => { println("key=" + v); },
                None => { println("key=none"); }
            };
            match ini_get(&ini, &"s", &"other") {
                Some(v) => { println("other=" + v); },
                None => { println("other=none"); }
            };
        },
        None => { println("key=parse-none"); }
    };
    match ini_parse(&"[s]\\nÄBC = 1\\n") {
        Ok(ini) => {
            match ini_get(&ini, &"s", &"äbc") {
                Some(v) => { println("uni=" + v); },
                None => { println("uni=none"); }
            };
        },
        Err(e) => { println("uni=err"); }
    };
    return 0;
}
"""
    got = kv(yev_program(td, "ini.yev", ["ini"], body))
    cp = configparser.ConfigParser(
        delimiters=(" ",), comment_prefixes=("#",),
        inline_comment_prefixes=(";",), allow_no_value=True)
    cp.read_string("[s]\nkey value\nbare\nother value ; note\n")
    check(got["key"] == cp["s"]["key"] == "value", "ini custom delimiter")
    check(got["other"] == cp["s"]["other"] == "value",
          "ini inline comment")
    check(got["uni"] == "1", "ini Unicode key lower-casing")

    # ---- engines: biometric policies, photo albums/EXIF,
    #      media pitch/crossfade/persistence ----
    body = """fn main() -> Int {
    var store = bio_policy_store_new();
    println("pol=" + to_string(bio_policy_set(&mut store, &"confirm-payment", 2, 60, false)));
    println("pol_bad=" + to_string(bio_policy_set(&mut store, &"bad name", 2, 60, false)));
    let encoded = bio_policies_encode(&store);
    match bio_policies_decode(&encoded) {
        Some(back) => {
            println("pol_rt=" + to_string(back.policies.len()));
            match bio_policy_get(&back, &"confirm-payment") {
                Some(p) => { println("pol_ttl=" + to_string(p.token_ttl_seconds)); },
                None => { println("pol_ttl=none"); }
            };
        },
        None => { println("pol_rt=none"); }
    };
    match bio_policies_decode(&"x|9|60|0\\n") {
        Some(back) => { println("pol_malformed=some"); },
        None => { println("pol_malformed=none"); }
    };
    println("auth6=" + to_string(bio_authenticator_set_valid(6)));
    println("auth3=" + to_string(bio_authenticator_set_valid(3)));
    println("dms=" + to_string(photo_dms_to_microdeg(51, 30000, 0)));
    println("dist=" + to_string(photo_gps_distance_m(30044100, 31235700, 29979100, 31134100)));
    println("pitch2=" + to_string(msess_pitch_shift_milli_semitones(2000)));
    println("pitch15=" + to_string(msess_pitch_shift_milli_semitones(1500)));
    var s = msess_new();
    msess_add_item(&mut s, 1, &"a|b", &"artist%", 180000);
    msess_add_item(&mut s, 2, &"second", &"x", 200000);
    msess_select(&mut s, 2);
    s.position_ms = 42000;
    match msess_decode(&msess_encode(&s)) {
        Some(restored) => {
            println("ms_pos=" + to_string(restored.position_ms));
            println("ms_title=" + restored.queue[0].title);
            println("ms_state=" + to_string(restored.state));
        },
        None => { println("ms_pos=none"); }
    };
    match msess_crossfade_start(1, 2, 4000) {
        Some(f) => {
            var fade = f;
            let gains = msess_crossfade_advance(&mut fade, 2000);
            println("fade=" + to_string(gains[0]) + "," + to_string(gains[1]) + "," + to_string(gains[2]));
            let done = msess_crossfade_advance(&mut fade, 2000);
            println("fade_done=" + to_string(done[2]));
        },
        None => { println("fade=none"); }
    };
    return 0;
}
"""
    got = kv(yev_program(
        td, "eng.yev", ["biometric", "photo", "media_session"], body))
    check(got["pol"] == "true" and got["pol_bad"] == "false",
          "bio policy validation")
    check(got["pol_rt"] == "1" and got["pol_ttl"] == "60",
          "bio policy persistence round-trip")
    check(got["pol_malformed"] == "none", "bio policy malformed refused")
    check(got["auth6"] == "true" and got["auth3"] == "false",
          "bio authenticator set rules")
    check(got["dms"] == "51500000", "photo DMS to microdegrees")

    def hav(a, b, c, d):
        p = math.pi / 180000000
        h = (math.sin((c - a) * p / 2) ** 2
             + math.cos(a * p) * math.cos(c * p)
             * math.sin((d - b) * p / 2) ** 2)
        return round(6371000 * 2 * math.asin(math.sqrt(h)))

    check(abs(int(got["dist"]) - hav(30044100, 31235700,
                                     29979100, 31134100)) <= 1,
          "photo GPS haversine vs math")
    check(got["pitch2"] == "12000", "media pitch octave")
    check(abs(int(got["pitch15"]) - round(12000 * math.log2(1.5))) <= 1,
          "media pitch vs math.log2")
    check(got["ms_pos"] == "42000" and got["ms_title"] == "a|b",
          "media session persistence")
    check(got["ms_state"] == str(3), "media restored paused, not playing")
    check(got["fade"] == "707,707,0" and got["fade_done"] == "1",
          "media crossfade equal-power run")

    # ---- formatter: long-line wrapping, idempotent ----
    messy = os.path.join(td, "messy.yev")
    with open(messy, "w") as f:
        f.write(
            "fn compute(alpha: Int, beta: Int, gamma: Int, "
            "delta: Int) -> Int { return alpha + beta + gamma + delta; }\n"
            "fn main() -> Int { println(compute(1000000, 2000000, "
            "3000000, 4000000) + compute(5000000, 6000000, 7000000, "
            "8000000)); return 0; }\n")
    before = run([YEVC, "run", messy]).stdout.strip()
    run([YEVC, "fmt", "-w", messy])
    formatted = open(messy).read()
    check(all(len(line) <= 100 for line in formatted.splitlines()),
          "fmt wraps lines to 100 cols", formatted)
    run([YEVC, "fmt", "--check", messy])
    check(True, "fmt --check passes after wrap")
    run([YEVC, "fmt", "-w", messy])
    check(open(messy).read() == formatted, "fmt wrap idempotent")
    after = run([YEVC, "run", messy]).stdout.strip()
    check(before == after == "36000000", "fmt preserves semantics")

    # ---- package manager: hyphen, ||, dist-tags, workspace ----
    registry = os.path.join(td, "registry")
    lib = os.path.join(td, "lib")

    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def make_lib(version, value):
        write(os.path.join(lib, "yev.toml"),
              f'[package]\nname = "mathx"\nversion = "{version}"\n'
              'entry = "src/lib.yev"\n\n[dependencies]\n')
        write(os.path.join(lib, "src/lib.yev"),
              f"fn answer() -> Int {{ return {value}; }}\n")
        run([YEVC, "publish", lib, registry])

    for version, value in [("1.0.0", 40), ("1.2.0", 42),
                           ("1.3.0-beta.1", 43), ("2.0.0", 44),
                           ("3.0.0", 45)]:
        make_lib(version, value)
    env = {"YEV_REGISTRY": registry}
    app = os.path.join(td, "app")

    def app_with(dep, expect, label, extra=""):
        write(os.path.join(app, "yev.toml"),
              '[package]\nname = "app"\nversion = "0.1.0"\n'
              'entry = "src/main.yev"\n\n[dependencies]\n'
              f'mathx = "{dep}"\n{extra}')
        write(os.path.join(app, "src/main.yev"),
              'import "pkg:mathx";\n'
              'fn main() -> Int { println(answer()); return 0; }\n')
        lock = os.path.join(app, "yev.lock")
        if os.path.exists(lock):
            os.remove(lock)
        run([YEVC, "build", app], env=env)
        out = run([os.path.join(app, "build/app")]).stdout.strip()
        check(out == str(expect), label, f"got {out}")

    app_with("1.0.0 - 1.2.0", 42, "pkg hyphen range picks highest in range")
    app_with("1.2 - 2", 44, "pkg hyphen partial upper widens")
    app_with("^1.0.0 || ^3.0.0", 45, "pkg || alternation")
    app_with("<1.2.0 || >=2.0.0, <3.0.0", 44, "pkg || with conjunction")
    app_with("latest", 45, "pkg dist-tag latest")
    # beta channel via registry state
    state = os.path.join(registry, ".registry")
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "channels.json"), "w") as f:
        json.dump({"channels": {"mathx": {"beta": "1.3.0-beta.1"}}}, f)
    app_with("beta", 43, "pkg dist-tag beta from channel")

    # workspace.dependencies inheritance + dev/optional parsing
    ws = os.path.join(td, "ws")
    write(os.path.join(ws, "yev.toml"),
          '[workspace]\nmembers = ["crates/a"]\n\n'
          '[workspace.dependencies]\nmathx = "1.0.0 - 1.2.0"\n')
    write(os.path.join(ws, "crates/a/yev.toml"),
          '[package]\nname = "a"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'mathx = { workspace = true }\n'
          'optx = { version = "^9.0.0", optional = true }\n\n'
          '[dev-dependencies]\ndevx = "^9.0.0"\n')
    write(os.path.join(ws, "crates/a/src/main.yev"),
          'import "pkg:mathx";\n'
          'fn main() -> Int { println(answer()); return 0; }\n')
    run([YEVC, "build", os.path.join(ws, "crates/a")], env=env)
    out = run([os.path.join(ws, "crates/a/build/a")]).stdout.strip()
    check(out == "42", "workspace.dependencies inheritance builds",
          f"got {out}")
    check(True, "dev/optional deps excluded from normal build")

    print(f"check_closure_stage9: {CHECKS} checks PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
