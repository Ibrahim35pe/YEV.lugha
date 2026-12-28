#!/usr/bin/env python3
"""Closure52-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-51
(gfx/mobile_ui, glob/ini/validation/url/datetime/markdown,
observability/animation/resource/audio/vision/ai,
websocket/zip/http/smtp/json): differential probes against
Python oracles (hashlib/zlib, ssl wildcard rules, float())
and known vectors (RFC 9000 varint/packet-number, semver.org
precedence, WCAG contrast, IDNA/punycode, SigV4 encoding)
over hash, random, navigation, location, game, x509, quic,
io, files_share, kv, collections, contracts, core,
net_idna, accessibility, plugin, https, data, cloud,
mqtt5, contacts_calendar, server, testkit, proptest,
graphics3d and ml. Each candidate was verified in code and
by running it before any fix. Six libraries fixed,
additions only, no new units:

1. server: server_status_text knew only 17 codes, so
   server_format_response emitted "HTTP/1.1 503 Status"
   while server_format_response_full said "Service
   Unavailable". Full IANA table now (as http_status_text).
2. random/testkit/proptest: rng_string /
   testkit_rng_string / prop_gen_string picked a random
   BYTE of the alphabet, so an Arabic alphabet produced
   invalid UTF-8 (19/20 generated strings invalid).
   Whole characters now; ASCII sequence unchanged.
   prop_shrink_string also shrank by bytes, splitting
   UTF-8 in candidates/counterexamples; character-based.
3. graphics3d/ml: float exponent scaling looped exp times
   (1e999999999 hung the OBJ / ONNX-cast parsers), gave
   0e400 = NaN and 5e-324 = 0. Capped exponent, exact
   1e22 chunk scaling, stop at 0/inf.

Checks: fixes present in source, 118 std units with
example + doc page each, and a probe program exercising
each fix compiles and prints the exact expected output
(yevc in target/, ../yev/target/, or PATH; static checks
still run without it).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


server = (ROOT / "std/server.yev").read_text()
check("server full status table",
      "closure52-b: the full IANA reason-phrase table" in server
      and 'status == 503 { return "Service Unavailable"; }'
      in server
      and 'status == 418 { return "I\'m a teapot"; }' in server)

for unit, helper in (("random", "rng_alphabet_chars"),
                     ("testkit", "testkit_alphabet_chars"),
                     ("proptest", "prop_alphabet_chars")):
    src = (ROOT / ("std/%s.yev" % unit)).read_text()
    check("%s alphabet whole characters" % unit,
          ("fn %s" % helper) in src
          and "alphabet.slice(at, at + 1)" not in src)

prop = (ROOT / "std/proptest.yev").read_text()
check("proptest shrink whole characters",
      "fn prop_join_chars" in prop
      and "shrink in whole characters" in prop)

for unit in ("graphics3d", "ml"):
    src = (ROOT / ("std/%s.yev" % unit)).read_text()
    check("%s capped chunked exponent" % unit,
          "closure52-b" in src
          and "10000000000000000000000.0" in src
          and "exp < 100000" in src)

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/encoding.yev";
import "{root}/std/random.yev";
import "{root}/std/testkit.yev";
import "{root}/std/proptest.yev";
import "{root}/std/server.yev";
import "{root}/std/graphics3d.yev";
import "{root}/std/ml.yev";
fn has_b(s: &String) -> Bool {{
    var i = 0;
    while i + 1 < s.len() {{
        if s.slice(i, i + 2) == "ب" {{ return false; }}
        i = i + 1;
    }}
    return true;
}}
fn main() -> Int {{
    var rng = rng_new(7);
    let s = rng_string(&mut rng, 8, &"اب");
    println("rng_string len=" + to_string(s.len())
        + " valid=" + to_string(utf8_is_valid(&s))
        + " s=" + s);
    var rng2 = rng_new(7);
    println("rng_ascii=" + rng_string(&mut rng2, 8, &"abc"));
    var trng = testkit_rng_new(7);
    let t = testkit_rng_string(&mut trng, 8, &"اب");
    println("testkit valid=" + to_string(utf8_is_valid(&t))
        + " t=" + t);
    var prng = testkit_rng_new(7);
    var bad = 0;
    var i = 0;
    while i < 20 {{
        let g = prop_gen_string(&mut prng, &"اب", 8, 5);
        if !utf8_is_valid(&g) {{ bad = bad + 1; }}
        i = i + 1;
    }}
    println("prop_gen_bad=" + to_string(bad));
    let shrunk = prop_shrink_string(&"ابابب", &"اب",
                                    has_b, 100);
    println("shrunk=" + shrunk.0 + " valid="
        + to_string(utf8_is_valid(&shrunk.0))
        + " steps=" + to_string(shrunk.1));
    println("status503=" + server_status_text(503));
    println("status418=" + server_status_text(418));
    println("status422=" + server_status_text(422));
    println("status599=" + server_status_text(599));
    println("status101=" + server_status_text(101));
    let resp = server_text(503, &"x");
    println("wire503_first="
        + server_format_response(&resp).slice(0, 32));
    println("g3_0e400=" + to_string(g3_parse_float(&"0e400")));
    println("g3_5e324="
        + to_string(g3_parse_float(&"5e-324")));
    println("g3_1e999=" + to_string(g3_parse_float(&"1e999")));
    println("g3_15e3=" + to_string(g3_parse_float(&"1.5e3")));
    println("g3_1em3=" + to_string(g3_parse_float(&"1e-3")));
    println("g3_huge="
        + to_string(g3_parse_float(&"1e999999999")));
    println("g3_huge_neg="
        + to_string(g3_parse_float(&"1e-999999999")));
    var ok: List<Bool> = [false];
    println("ml_0e400=" + to_string(
        ml_onnx_parse_float_string(&"0e400", &mut ok))
        + " ok=" + to_string(ok[0]));
    println("ml_5e324=" + to_string(
        ml_onnx_parse_float_string(&"5e-324", &mut ok)));
    println("ml_huge=" + to_string(
        ml_onnx_parse_float_string(&"1e999999999", &mut ok)));
    return 0;
}}
"""

EXPECTED = [
    "rng_string len=16 valid=true s=بباااااا",
    "rng_ascii=bcaabbba",
    "testkit valid=true t=بببابااب",
    "prop_gen_bad=0",
    "shrunk=ب valid=true steps=7",
    "status503=Service Unavailable",
    "status418=I'm a teapot",
    "status422=Unprocessable Content",
    "status599=Status",
    "status101=Switching Protocols",
    "wire503_first=HTTP/1.1 503 Service Unavailable",
    "g3_0e400=0",
    "g3_5e324=4.940656e-324",
    "g3_1e999=inf",
    "g3_15e3=1500",
    "g3_1em3=0.001",
    "g3_huge=inf",
    "g3_huge_neg=0",
    "ml_0e400=0 ok=true",
    "ml_5e324=4.940656e-324",
    "ml_huge=inf",
]

yevc = None
for cand in (ROOT / "target/release/yevc",
             ROOT / "target/debug/yevc",
             ROOT.parent / "yev/target/release/yevc",
             ROOT.parent / "yev/target/debug/yevc"):
    if cand.exists() and os.access(cand, os.X_OK):
        yevc = str(cand)
        break
if yevc is None:
    yevc = shutil.which("yevc")

if yevc is None:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe52b.yev"
        probe.write_text(PROBE.format(root=ROOT))
        r = subprocess.run([yevc, "run", str(probe)],
                           capture_output=True, text=True,
                           timeout=300)
        got = r.stdout.rstrip("\n").splitlines()
        check("probe compiles and runs", r.returncode == 0)
        if got != EXPECTED:
            print("expected:", EXPECTED)
            print("got:     ", got)
            print("stderr:  ", r.stderr[:500])
        check("probe output exact (%d lines)" % len(EXPECTED),
              got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
