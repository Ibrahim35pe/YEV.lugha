#!/usr/bin/env python3
"""Closure batch 27 track B checks (stage 7 remainders).

Verified actual gaps first: batches 10-11 had closed
the headline SOF11/hierarchical/progressive-arithmetic
surfaces; the tails were SOF11 single-scan 1x1/one DAC
table, hierarchical two-level 4:4:4 with no progressive
differential (SOF6/SOF14) or subsampled encoder,
progressive arithmetic 4:4:4/1-or-3-components/fixed
script/default DAC, plugin runtime isolation (audit
only, no execution), and contracts loop/invariant
proving (prover rejected loops).

Checks: YEV roundtrips with exact/near-exact sample
comparison, Python marker analysis, Pillow/libjpeg
decoding the SOF10-sampled and SOF2 outputs (libjpeg
decodes neither SOF11 nor hierarchical streams; those
are exact-checked against YEV's decoder and marker
analysis, named in docs/closure27-b.md), real
`yevc plugin-run` isolation (grant refusal, sandbox
audit, filesystem confinement, cleared environment,
timeout, crash), and `yevc check --prove-contracts`
loop/class invariant verdicts.

Sequential; scratch under target/check-tmp. No new
std units, no push. Blocked yev.net UTS #46/DNSSEC
and yev.device/media untouched; device proof last.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure27-b"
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


def run(cmd, timeout=300, cwd=None, env=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=cwd, env=env)


def markers(data):
    out = []
    pos = 0
    while pos + 1 < len(data):
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        pos += 2
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            out.append((marker, None))
            if marker == 0xD9:
                break
            continue
        length = int.from_bytes(data[pos:pos + 2], "big")
        out.append((marker, data[pos + 2:pos + length]))
        pos += length
        if marker == 0xDA:
            while pos + 1 < len(data):
                if data[pos] == 0xFF and data[pos + 1] not in (0, 0xFF) \
                        and not 0xD0 <= data[pos + 1] <= 0xD7:
                    break
                pos += 2 if data[pos] == 0xFF else 1
    return out


PROBE = r'''
import "std/media.yev";

fn plane(w: Int, h: Int, base: Int) -> List<Int> {
    var samples: List<Int> = [];
    var y = 0;
    while y < h {
        var x = 0;
        while x < w {
            samples.push(base + x * 2 + y * 3);
            x = x + 1;
        }
        y = y + 1;
    }
    return samples;
}

fn join3(a: &List<Int>, b: &List<Int>, c: &List<Int>) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < a.len() { out.push(a[i]); i = i + 1; }
    i = 0;
    while i < b.len() { out.push(b[i]); i = i + 1; }
    i = 0;
    while i < c.len() { out.push(c[i]); i = i + 1; }
    return out;
}

fn report(label: &String, data: &String, expect: &List<Int>,
          max_allowed: Int) -> Unit {
    if data.len() == 0 {
        println("FAIL " + label + " empty-encode");
        return;
    }
    match media_jpeg_decode_result(data) {
        Ok(img) => {
            var max_diff = 0;
            var i = 0;
            while i < expect.len() && i < img.plane_samples.len() {
                var d = img.plane_samples[i] - expect[i];
                if d < 0 { d = 0 - d; }
                if d > max_diff { max_diff = d; }
                i = i + 1;
            }
            if img.plane_samples.len() == expect.len()
                && max_diff <= max_allowed {
                println("ok " + label + " maxdiff "
                    + to_string(max_diff));
            } else {
                println("FAIL " + label + " planes "
                    + to_string(img.plane_samples.len()) + "/"
                    + to_string(expect.len()) + " maxdiff "
                    + to_string(max_diff));
            }
        },
        Err(e) => { println("FAIL " + label + " " + e); },
    };
}

fn main() -> Int {
    let y_plane = plane(32, 24, 40);
    let cb_plane = plane(16, 12, 90);
    let cr_plane = plane(16, 12, 120);
    let sampled = join3(&y_plane, &cb_plane, &cr_plane);
    var hs: List<Int> = [2, 1, 1];
    var vs: List<Int> = [2, 1, 1];
    var predictors: List<Int> = [1, 2, 4];
    var points: List<Int> = [0, 0, 0];
    var bounds_l: List<Int> = [0, 2, 1];
    var bounds_u: List<Int> = [1, 5, 3];
    // SOF11 per-component scans, own predictor/DAC.
    let sof11 = media_jpeg_encode_lossless_arith_sampled(
        32, 24, 3, 8, &hs, &vs, &predictors, &points,
        &bounds_l, &bounds_u, 0, false, &sampled);
    write_file(&"sof11_sampled.jpg", &sof11);
    report(&"sof11-sampled-multiscan", &sof11, &sampled, 0);
    // SOF11 interleaved subsampled with restarts
    // (MCU row = ceil(32/2) = 16 units).
    var same_pred: List<Int> = [2, 2, 2];
    let sof11i = media_jpeg_encode_lossless_arith_sampled(
        32, 24, 3, 8, &hs, &vs, &same_pred, &points,
        &bounds_l, &bounds_u, 16, true, &sampled);
    write_file(&"sof11_interleaved.jpg", &sof11i);
    report(&"sof11-interleaved-restart", &sof11i, &sampled, 0);
    // SOF11 refusals.
    let bad_restart = media_jpeg_encode_lossless_arith_sampled(
        32, 24, 3, 8, &hs, &vs, &same_pred, &points,
        &bounds_l, &bounds_u, 7, true, &sampled);
    if bad_restart.len() == 0 {
        println("ok sof11-bad-restart-refused");
    } else {
        println("FAIL sof11-bad-restart-refused");
    }
    // Progressive arithmetic sampled, custom script,
    // DAC conditioning, restart intervals.
    var script: List<Int> = [0 - 1, 0, 0, 0, 0,
        0, 1, 63, 0, 0, 1, 1, 63, 0, 0, 2, 1, 63, 0, 0];
    var dc_l: List<Int> = [1, 0, 2];
    var dc_u: List<Int> = [3, 1, 4];
    var ac_k: List<Int> = [3, 5, 9];
    let prog = media_jpeg_encode_progressive_arithmetic_sampled(
        32, 24, 3, 8, &hs, &vs, 90, &sampled, &script, 2,
        &dc_l, &dc_u, &ac_k);
    write_file(&"prog_arith_sampled.jpg", &prog);
    report(&"prog-arith-sampled-dac", &prog, &sampled, 8);
    // Default script + default DAC, 4 components 4:4:4.
    let gray = plane(24, 16, 60);
    var four: List<Int> = [];
    var i = 0;
    while i < 4 {
        var j = 0;
        while j < gray.len() {
            four.push(gray[j] + i * 10);
            j = j + 1;
        }
        i = i + 1;
    }
    var ones: List<Int> = [1, 1, 1, 1];
    var empty: List<Int> = [];
    var empty2: List<Int> = [];
    var empty3: List<Int> = [];
    var empty4: List<Int> = [];
    let prog4 = media_jpeg_encode_progressive_arithmetic_sampled(
        24, 16, 4, 8, &ones, &ones, 90, &four, &empty, 0,
        &empty2, &empty3, &empty4);
    report(&"prog-arith-4comp", &prog4, &four, 8);
    // Invalid script refused (AC refinement first).
    var bad_script: List<Int> = [0 - 1, 0, 0, 0, 0,
        0, 1, 63, 1, 0, 1, 1, 63, 0, 0, 2, 1, 63, 0, 0];
    let bad_prog = media_jpeg_encode_progressive_arithmetic_sampled(
        32, 24, 3, 8, &hs, &vs, 90, &sampled, &bad_script, 0,
        &dc_l, &dc_u, &ac_k);
    if bad_prog.len() == 0 {
        println("ok prog-bad-script-refused");
    } else {
        println("FAIL prog-bad-script-refused");
    }
    // SOF2 progressive Huffman sampled.
    let prog_huff = media_jpeg_encode_progressive_huffman_sampled(
        32, 24, 3, 8, &hs, &vs, 90, &sampled, &empty, 3);
    write_file(&"prog_huff_sampled.jpg", &prog_huff);
    report(&"prog-huffman-sampled", &prog_huff, &sampled, 8);
    // Hierarchical lossless: 3 and 4 levels, both
    // entropy codings, exact.
    let odd = plane(37, 29, 30);
    let hier3 = media_jpeg_encode_hierarchical_lossless_levels(
        37, 29, 1, 8, true, 3, &odd);
    write_file(&"hier3_arith.jpg", &hier3);
    report(&"hier-lossless-3level-arith", &hier3, &odd, 0);
    let hier4 = media_jpeg_encode_hierarchical_lossless_levels(
        37, 29, 1, 8, false, 4, &odd);
    write_file(&"hier4_huff.jpg", &hier4);
    report(&"hier-lossless-4level-huff", &hier4, &odd, 0);
    // Hierarchical progressive differential sampled:
    // SOF14 arithmetic and SOF6 Huffman.
    let hier14 = media_jpeg_encode_hierarchical_dct_sampled(
        32, 24, 3, 8, true, 90, &hs, &vs, &sampled);
    write_file(&"hier_sof14.jpg", &hier14);
    report(&"hier-prog-diff-sof14", &hier14, &sampled, 10);
    let hier6 = media_jpeg_encode_hierarchical_dct_sampled(
        32, 24, 3, 8, false, 90, &hs, &vs, &sampled);
    write_file(&"hier_sof6.jpg", &hier6);
    report(&"hier-prog-diff-sof6", &hier6, &sampled, 10);
    // 4:4:4 progressive differential wrapper.
    let hier444 = media_jpeg_encode_hierarchical_progressive_dct_planes(
        24, 16, 1, 8, true, 90, &gray);
    report(&"hier-prog-diff-444", &hier444, &gray, 10);
    return 0;
}
'''


def jpeg_checks():
    src = ROOT / ".closure27-b-probe.yev"
    src.write_text(PROBE)
    out = TMP / "probe"
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        check("jpeg probe builds", r.returncode == 0,
              (r.stderr or "")[-500:])
        if r.returncode != 0:
            return
        r = run([str(out)], cwd=TMP)
        for line in r.stdout.splitlines():
            if line.startswith("ok "):
                check("yev " + line[3:], True)
            elif line.startswith("FAIL "):
                check("yev " + line[5:], False)
        check("jpeg probe ran", r.returncode == 0,
              (r.stderr or "")[-500:])
    finally:
        src.unlink(missing_ok=True)

    def blob(name):
        return (TMP / name).read_bytes()

    m = [x for x, _ in markers(blob("sof11_sampled.jpg"))]
    check("sof11 sampled marker order SOI/SOF11/DAC/SOSx3/EOI",
          m == [0xD8, 0xCB, 0xCC, 0xDA, 0xDA, 0xDA, 0xD9], str(m))
    dac = [p for x, p in markers(blob("sof11_sampled.jpg"))
           if x == 0xCC][0]
    check("sof11 DAC tables 1:(2,5) 2:(1,3)",
          list(dac) == [1, 0x52, 2, 0x31], str(list(dac)))
    m = [x for x, _ in markers(blob("sof11_interleaved.jpg"))]
    check("sof11 interleaved DRI + one SOS",
          m == [0xD8, 0xCB, 0xCC, 0xDD, 0xDA, 0xD9], str(m))
    check("sof11 interleaved RST present",
          b"\xff\xd0" in blob("sof11_interleaved.jpg"))
    m = markers(blob("prog_arith_sampled.jpg"))
    kinds = [x for x, _ in m]
    check("sof10 sampled markers DQT/DAC/SOF10/DRI/SOSx4",
          kinds == [0xD8, 0xDB, 0xDB, 0xCC, 0xCA, 0xDD,
                    0xDA, 0xDA, 0xDA, 0xDA, 0xD9], str(kinds))
    dac = [p for x, p in m if x == 0xCC][0]
    check("sof10 DAC dc/ac conditioning pairs",
          list(dac) == [0, 0x31, 0x10, 3, 2, 0x42, 0x12, 9],
          str(list(dac)))
    m = [x for x, _ in markers(blob("prog_huff_sampled.jpg"))]
    check("sof2 sampled markers",
          m[:5] == [0xD8, 0xDB, 0xDB, 0xC2, 0xC4] and 0xDD in m,
          str(m))
    for name, frames in (("hier3_arith.jpg", [0xCB, 0xCF, 0xCF]),
                         ("hier4_huff.jpg", [0xC3, 0xC7, 0xC7, 0xC7])):
        m = [x for x, _ in markers(blob(name))]
        sofs = [x for x in m if x in (0xC3, 0xC7, 0xCB, 0xCF)]
        check(f"{name} DHP + {len(frames)} frames + EXP between",
              m[1] == 0xDE and sofs == frames
              and m.count(0xDF) == len(frames) - 1, str(m))
    for name, base, diff in (("hier_sof14.jpg", 0xCA, 0xCE),
                             ("hier_sof6.jpg", 0xC2, 0xC6)):
        m = [x for x, _ in markers(blob(name))]
        check(f"{name} DHP/base/EXP/differential order",
              m.index(0xDE) < m.index(base) < m.index(0xDF)
              < m.index(diff), str(m))
    # Pillow/libjpeg cross-check where it can decode.
    try:
        from PIL import Image
        for name in ("prog_arith_sampled.jpg",
                     "prog_huff_sampled.jpg"):
            img = Image.open(TMP / name)
            img.load()
            check(f"pillow decodes {name} 32x24",
                  img.size == (32, 24), str(img.size))
    except Exception as e:  # noqa: BLE001
        check("pillow available", False, str(e))


PLUGIN = """// @plugin name=greeter version=1.0.0
// @capability greet
// @permission log
// @entry greet_main
fn greet_main(argument: String) -> String {
    println("plugin log line");
    return "hello " + argument;
}
"""


def plugin_checks():
    work = TMP / "plugin"
    work.mkdir(parents=True, exist_ok=True)
    plugin = work / "greeter.yev"
    plugin.write_text(PLUGIN)

    def prun(path, *extra, env=None):
        return run([str(YEVC), "plugin-run", str(path),
                    "--capability", "greet", *extra],
                   timeout=120, env=env)

    r = prun(plugin, "--input", "world", "--permissions", "log",
             "--work-dir", str(work / "run1"))
    check("plugin-run executes entry isolated",
          r.returncode == 0 and "hello world" in r.stdout
          and "plugin log line" in r.stdout,
          r.stdout + r.stderr)
    check("plugin-run reports sandbox on stderr",
          "plugin-run: greeter" in r.stderr and "sandbox=" in r.stderr,
          r.stderr)
    r = prun(plugin, "--input", "world")
    check("plugin-run refuses ungranted declared permission",
          r.returncode == 1 and "did not grant" in r.stderr, r.stderr)
    r = run([str(YEVC), "plugin-run", str(plugin),
             "--capability", "nope", "--permissions", "log"])
    check("plugin-run refuses undeclared capability",
          r.returncode == 1 and "does not declare capability" in r.stderr,
          r.stderr)

    evil = work / "evil.yev"
    evil.write_text(PLUGIN.replace(
        'println("plugin log line");\n    return "hello " + argument;',
        'return read_file(&"/etc/hostname");'))
    r = prun(evil, "--permissions", "log")
    check("plugin-run audit refuses ungranted read_file",
          r.returncode == 1 and "storage-read" in r.stderr, r.stderr)

    escape = work / "escape.yev"
    escape.write_text("""// @plugin name=escape version=1.0.0
// @capability greet
// @permission storage-write
// @entry greet_main
fn greet_main(argument: String) -> String {
    let errno = io_write_file(&"../escape.txt", &"pwned");
    let inside = io_write_file(&"inside.txt", &"ok");
    return "escape-errno " + to_string(errno)
        + " inside-errno " + to_string(inside);
}
""")
    r = prun(escape, "--permissions", "storage-write",
             "--work-dir", str(work / "run-escape"))
    escaped = (work / "run-escape" / "escape.txt").exists() \
        or (work / "escape.txt").exists()
    check("plugin-run confines writes to output dir",
          r.returncode == 0 and not escaped
          and "inside-errno 0" in r.stdout
          and "escape-errno 0" not in r.stdout,
          r.stdout + r.stderr)

    env_plugin = work / "envp.yev"
    env_plugin.write_text("""// @plugin name=envp version=1.0.0
// @capability greet
// @permission env
// @entry greet_main
fn greet_main(argument: String) -> String {
    var secret = "none";
    match env(&"YEV_TEST_SECRET") {
        Some(v) => { secret = v; },
        None => {},
    };
    var name = "none";
    match env(&"YEV_PLUGIN_NAME") {
        Some(v) => { name = v; },
        None => {},
    };
    return "secret=" + secret + " name=" + name;
}
""")
    env = dict(os.environ, YEV_TEST_SECRET="host-secret")
    r = prun(env_plugin, "--permissions", "env", env=env)
    check("plugin-run clears host environment",
          r.returncode == 0 and "secret=none" in r.stdout
          and "name=envp" in r.stdout, r.stdout + r.stderr)

    slow = work / "slow.yev"
    slow.write_text("""// @plugin name=slow version=1.0.0
// @capability greet
// @entry greet_main
fn greet_main(argument: String) -> String {
    var i = 0;
    while true {
        i = i + 1;
    }
    return to_string(i);
}
""")
    r = prun(slow, "--timeout-ms", "500")
    check("plugin-run timeout kills plugin",
          r.returncode == 1 and "timed out" in r.stderr, r.stderr)

    crash = work / "crash.yev"
    crash.write_text("""// @plugin name=crash version=1.0.0
// @capability greet
// @entry greet_main
fn greet_main(argument: String) -> String {
    var zero = argument.len() - argument.len();
    return to_string(1 / zero);
}
""")
    r = prun(crash, "--input", "x")
    check("plugin-run crash is named error, host survives",
          r.returncode == 1 and "failed in isolation" in r.stderr,
          r.stderr)


CONTRACT_CASES = [
    ("loop invariant+variant proven", """
fn count(n: Int) -> Int requires n >= 0 ensures result == n {
    var i = 0;
    while i < n invariant i >= 0 && i <= n variant n - i {
        i = i + 1;
    }
    return i;
}
fn main() -> Int { return count(3); }
""", 0, ["prove: count ensures[0] proven",
         "prove: count loop-invariant[0] proven",
         "prove: count variant[0] proven"]),
    ("for loop invariant proven", """
fn sum(n: Int) -> Int requires n >= 0 ensures result >= 0 {
    var total = 0;
    for i in 0..n invariant total >= 0 && i >= 0 && i <= n {
        total = total + i;
    }
    return total;
}
fn main() -> Int { return sum(3); }
""", 0, ["prove: sum ensures[0] proven",
         "prove: sum loop-invariant[0] proven"]),
    ("false invariant refuted", """
fn f(n: Int) -> Int requires n >= 0 ensures result >= 0 {
    var i = 0;
    while i < n + 5 invariant i <= n {
        i = i + 1;
    }
    return i;
}
fn main() -> Int { return f(3); }
""", 1, ["prove: f loop-invariant[0] refuted"]),
    ("loop without invariant: exit condition used", """
fn f(n: Int) -> Int requires n >= 0 ensures result >= n {
    var i = 0;
    while i < n {
        i = i + 1;
    }
    return i;
}
fn main() -> Int { return f(3); }
""", 0, ["prove: f ensures[0] proven"]),
    ("break and return inside loop", """
fn f(n: Int) -> Int requires n >= 0 ensures result >= 0 {
    var i = 0;
    while i < n invariant i >= 0 {
        if i == 3 {
            break;
        }
        i = i + 1;
    }
    return i;
}
fn g(n: Int) -> Int requires n >= 0 ensures result >= 0 {
    var i = 0;
    loop invariant i >= 0 {
        if i >= n {
            return i;
        }
        i = i + 1;
    }
    return i;
}
fn main() -> Int { return f(3) + g(3); }
""", 0, ["prove: f ensures[0] proven",
         "prove: g ensures[0] proven",
         "prove: g loop-invariant[0] proven"]),
    ("class invariant proven", """
class Account {
    balance: Int,
    invariant self.balance >= 0
    fn deposit(self: &mut Self, amount: Int) -> Int
        requires amount > 0
        ensures result == old(self.balance) + amount
    {
        self.balance = self.balance + amount;
        return self.balance;
    }
}
fn main() -> Int { return 0; }
""", 0, ["prove: Account.deposit ensures[0] proven",
         "prove: Account.deposit invariant[0] proven"]),
    ("class invariant violation refuted", """
class Account {
    balance: Int,
    invariant self.balance >= 0
    fn drain(self: &mut Self, amount: Int) -> Int
        requires amount > 0
    {
        self.balance = self.balance - amount;
        return self.balance;
    }
}
fn main() -> Int { return 0; }
""", 1, ["prove: Account.drain invariant[0] refuted"]),
    ("nonlinear invariant honestly unproven", """
fn sum_to(n: Int) -> Int
    requires n >= 0
    ensures result == n * (n - 1) / 2
{
    var i = 0;
    var sum = 0;
    while i < n
        invariant sum == i * (i - 1) / 2
        invariant i >= 0 && i <= n
        variant n - i
    {
        sum = sum + i;
        i = i + 1;
    }
    return sum;
}
fn main() -> Int { return sum_to(10); }
""", 0, ["unproven"]),
]


def contract_checks():
    work = TMP / "contracts"
    work.mkdir(parents=True, exist_ok=True)
    for idx, (label, src, code, needles) in enumerate(CONTRACT_CASES):
        path = work / f"case{idx}.yev"
        path.write_text(src)
        r = run([str(YEVC), "check", "--prove-contracts", str(path)],
                timeout=120)
        check(f"contracts: {label}",
              r.returncode == code
              and all(n in r.stdout for n in needles),
              f"rc={r.returncode} out={r.stdout} err={r.stderr}")


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    jpeg_checks()
    plugin_checks()
    contract_checks()
    # Outside-developer example.
    r = run([str(YEVC), "build",
             str(ROOT / "examples" / "closure27_b.yev"),
             "-o", str(TMP / "example")])
    check("example closure27_b builds", r.returncode == 0,
          (r.stderr or "")[-500:])
    if r.returncode == 0:
        r = run([str(TMP / "example")], cwd=TMP)
        check("example closure27_b runs",
              r.returncode == 0
              and "sof11-sampled" in r.stdout
              and "mismatches 0" in r.stdout
              and "isolation plan ok true" in r.stdout,
              r.stdout + r.stderr)
        print(r.stdout)
    print(f"closure27-b: {CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
