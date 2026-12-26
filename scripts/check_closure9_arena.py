#!/usr/bin/env python3
"""Closure batch 9: arena/runtime remainders.

Batch 8 left three remainders: the libc and Stage 0
AArch64 runtimes still leaked temporaries (calloc/free
only), collection was disabled permanently after any
spawn, and there was no compaction. This script checks:

- allocation churn with live-data verification and
  bounded peak RSS through the syscall, libc, and
  self-compiler runtimes;
- threaded churn through all three (collection keeps
  running after spawn, via the SIGUSR2 stop-the-world
  handshake), including a worker whose live data exists
  only on its own stack while the main thread collects,
  and 300 sequential spawn/join cycles (slot reuse);
- page return: a program that builds a ~64 MiB live
  set, drops it, and churns must show current RSS fall
  back near its small-live-set level (coalescing +
  MADV_DONTNEED / chunk release; moving compaction is
  not safe under conservative roots);
- Stage 0 AArch64 emission assembles with the real
  collector (not a stub), and the self compiler's
  AArch64 translation still assembles with the collector
  stubbed;
- the gen-1/gen-2 fixed point is byte-identical with
  the new runtime text, at bounded RSS;
- differential examples across syscall/libc/self.

Peak RSS is the child's ru_maxrss. Sequential; set
TMPDIR under target/ when memory is tight.
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []

CHURN = """
fn churn(n: Int) -> Int {
    var total: Int = 0;
    var i: Int = 0;
    while i < n {
        var s: String = "garbage-" + to_string(i)
            + "-padding-padding-padding-padding";
        var xs: List<Int> = [i, i + 1, i + 2, i + 3];
        total = total + s.len() + xs[3];
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    var keep: List<String> = [];
    var i: Int = 0;
    while i < 2000 {
        keep.push("keep-" + to_string(i) + "-value");
        i = i + 1;
    }
    var acc: Int = 0;
    var round: Int = 0;
    while round < 8 {
        acc = acc + churn(60000);
        round = round + 1;
    }
    var bad: Int = 0;
    i = 0;
    while i < 2000 {
        if keep[i] != "keep-" + to_string(i) + "-value" {
            bad = bad + 1;
        }
        i = i + 1;
    }
    println(acc);
    println(bad);
    println(keep[1999]);
    return bad;
}
"""

THREADED = """
fn churn(n: Int) -> Int {
    var total: Int = 0;
    var i: Int = 0;
    while i < n {
        var s: String = "t-" + to_string(i)
            + "-padding-padding-padding-padding-padding";
        var xs: List<Int> = [i, i + 1, i + 2, i + 3];
        total = total + s.len() + xs[3];
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    var keep: List<String> = [];
    var i: Int = 0;
    while i < 1000 {
        keep.push("keep-" + to_string(i) + "-value");
        i = i + 1;
    }
    let w1 = spawn(|| -> Int { return churn(300000); });
    let w2 = spawn(|| -> Int { return churn(300000); });
    let mine: Int = churn(300000);
    let a: Int = w1.join();
    let b: Int = w2.join();
    var bad: Int = 0;
    i = 0;
    while i < 1000 {
        if keep[i] != "keep-" + to_string(i) + "-value" {
            bad = bad + 1;
        }
        i = i + 1;
    }
    println(mine);
    println(a == mine);
    println(b == mine);
    println(bad);
    println(keep[999]);
    return bad;
}
"""

STW = """
fn churn(n: Int) -> Int {
    var total: Int = 0;
    var i: Int = 0;
    while i < n {
        var s: String = "g-" + to_string(i)
            + "-padding-padding-padding-padding";
        var xs: List<Int> = [i, i + 1, i + 2, i + 3];
        total = total + s.len() + xs[3];
        i = i + 1;
    }
    return total;
}
fn worker() -> Int {
    var keep: List<String> = [];
    var i: Int = 0;
    while i < 1500 {
        keep.push("wkeep-" + to_string(i) + "-value");
        i = i + 1;
    }
    sleep_ms(2500);
    var bad: Int = 0;
    i = 0;
    while i < 1500 {
        if keep[i] != "wkeep-" + to_string(i) + "-value" {
            bad = bad + 1;
        }
        i = i + 1;
    }
    return bad * 1000000 + churn(200000);
}
fn main() -> Int {
    let w = spawn(|| -> Int { return worker(); });
    var mine: Int = churn(600000);
    let theirs: Int = w.join();
    println(mine);
    println(theirs);
    var i: Int = 0;
    var acc: Int = 0;
    while i < 300 {
        let t = spawn(|| -> Int { return churn(3000); });
        acc = acc + t.join();
        i = i + 1;
    }
    println(acc);
    println("done");
    return 0;
}
"""

COMPACT = """
fn churn(n: Int) -> Int {
    var total: Int = 0;
    var i: Int = 0;
    while i < n {
        var s: String = "c-" + to_string(i)
            + "-padding-padding-padding-padding-padding";
        total = total + s.len();
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    var big: List<String> = [];
    var i: Int = 0;
    while i < 4000 {
        var s: String = "x";
        var j: Int = 0;
        while j < 14 { s = s + s; j = j + 1; }
        big.push(s + to_string(i));
        i = i + 1;
    }
    println(big[3999].len());
    sleep_ms(3000);
    big = [];
    var acc: Int = churn(400000);
    println(acc);
    sleep_ms(3000);
    println(big.len());
    return 0;
}
"""

BIGLIVE = """
struct Node { name: String, vals: List<Int>, next: Int }
fn churn(n: Int) -> Int {
    var total: Int = 0;
    var i: Int = 0;
    while i < n {
        var s: String = "garbage-" + to_string(i)
            + "-padding-padding-padding-padding-padding-padding";
        var xs: List<Int> = [i, i + 1, i + 2, i + 3, i + 4, i + 5];
        var node: Node = Node { name: s, vals: xs, next: i };
        total = total + node.name.len() + node.vals[5];
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    var keep: List<Node> = [];
    var i: Int = 0;
    while i < 60000 {
        keep.push(Node {
            name: "keep-" + to_string(i) + "-value-padding-padding",
            vals: [i, i * 2, i * 3], next: i });
        i = i + 1;
    }
    var acc: Int = 0;
    var round: Int = 0;
    while round < 10 {
        acc = acc + churn(80000);
        acc = acc + keep[round * 5000].vals[2];
        round = round + 1;
    }
    var bad: Int = 0;
    i = 0;
    while i < 60000 {
        if keep[i].name
            != "keep-" + to_string(i) + "-value-padding-padding" {
            bad = bad + 1;
        }
        if keep[i].vals[1] != i * 2 { bad = bad + 1; }
        i = i + 1;
    }
    println(acc);
    println(bad);
    println(keep[59999].name);
    return bad;
}
"""


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


class Result:
    def __init__(self, returncode, stdout, stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def run_measured(cmd, timeout=600):
    """Run one child; peak RSS from wait4 rusage."""
    import signal
    rfd, wfd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.dup2(wfd, 1)
        os.dup2(wfd, 2)
        os.close(rfd)
        os.close(wfd)
        os.execv(cmd[0], cmd)
    os.close(wfd)
    chunks = []
    deadline = time.time() + timeout
    os.set_blocking(rfd, False)
    status = None
    rusage = None
    while True:
        try:
            data = os.read(rfd, 65536)
            if data:
                chunks.append(data)
        except BlockingIOError:
            pass
        wpid, st, ru = os.wait4(pid, os.WNOHANG)
        if wpid == pid:
            status, rusage = st, ru
            break
        if time.time() > deadline:
            os.kill(pid, signal.SIGKILL)
            _, status, rusage = os.wait4(pid, 0)
            break
        time.sleep(0.02)
    while True:
        try:
            data = os.read(rfd, 65536)
        except BlockingIOError:
            break
        if not data:
            break
        chunks.append(data)
    os.close(rfd)
    rc = os.waitstatus_to_exitcode(status)
    return (Result(rc, b"".join(chunks).decode(errors="replace")),
            rusage.ru_maxrss / 1024.0)


def run_rss_series(exe, timeout=120):
    """Poll current RSS; return (rc, stdout, max, tail)."""
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            text=True)
    samples = []
    deadline = time.time() + timeout
    while proc.poll() is None and time.time() < deadline:
        try:
            for line in open(f"/proc/{proc.pid}/status"):
                if line.startswith("VmRSS:"):
                    samples.append(int(line.split()[1]) / 1024.0)
        except FileNotFoundError:
            break
        time.sleep(0.1)
    out = proc.stdout.read()
    tail = sorted(samples[-15:])[len(samples[-15:]) // 2] \
        if samples else 0.0
    return proc.returncode, out, max(samples or [0.0]), tail


def build_stage0(src, exe, linker_cc=False):
    cmd = [str(YEVC), "build", str(src), "-o", str(exe)]
    if linker_cc:
        cmd.append("--linker=cc")
    result = subprocess.run(cmd, capture_output=True, text=True,
                            timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"stage0 build {src} failed:\n"
                           f"{result.stdout}{result.stderr}")


def build_self(gen1, src, exe, tmp, tag):
    asm = tmp / f"{tag}.s"
    result = subprocess.run([str(gen1), str(src), str(asm)],
                            capture_output=True, text=True,
                            timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"self compile {src} failed:\n"
                           f"{result.stdout}{result.stderr}")
    result = subprocess.run(
        ["cc", "-nostdlib", "-static", str(asm), "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"cc link {tag} failed:\n"
                           f"{result.stdout}{result.stderr}")


def main():
    if not YEVC.exists():
        print(f"yevc not built at {YEVC}")
        return 1
    with tempfile.TemporaryDirectory(
            prefix="yev-arena9-",
            dir=os.environ.get("TMPDIR")) as td:
        tmp = Path(td)
        churn = tmp / "churn.yev"
        churn.write_text(CHURN)
        threaded = tmp / "threaded.yev"
        threaded.write_text(THREADED)
        stw = tmp / "stw.yev"
        stw.write_text(STW)
        compact = tmp / "compact.yev"
        compact.write_text(COMPACT)
        biglive = tmp / "biglive.yev"
        biglive.write_text(BIGLIVE)

        gen1 = tmp / "gen1"
        build_stage0(ROOT / "selfhost" / "compiler.yev", gen1)

        # Churn: syscall vs libc vs self, bounded RSS.
        outputs = {}
        for tag, builder in (
                ("syscall", lambda s, e: build_stage0(s, e)),
                ("libc", lambda s, e: build_stage0(s, e, True)),
                ("self", lambda s, e: build_self(
                    gen1, s, e, tmp, f"churn-{tag}"))):
            exe = tmp / f"churn-{tag}"
            builder(churn, exe)
            got, rss = run_measured([str(exe)])
            outputs[tag] = got.stdout
            check(got.returncode == 0
                  and "\n0\nkeep-1999-value\n" in got.stdout
                  and rss < 64,
                  f"churn {tag}: live data intact, "
                  f"peak RSS {rss:.1f} MiB",
                  f"{got.returncode} {got.stdout!r}")
        check(outputs["syscall"] == outputs["libc"]
              == outputs["self"],
              "churn output identical across runtimes")

        # Threaded churn: collection after spawn.
        outputs = {}
        for tag, builder in (
                ("syscall", lambda s, e: build_stage0(s, e)),
                ("libc", lambda s, e: build_stage0(s, e, True)),
                ("self", lambda s, e: build_self(
                    gen1, s, e, tmp, f"threaded-{tag}"))):
            exe = tmp / f"threaded-{tag}"
            builder(threaded, exe)
            got, rss = run_measured([str(exe)])
            outputs[tag] = got.stdout
            check(got.returncode == 0
                  and "true\ntrue\n0\nkeep-999-value\n"
                  in got.stdout and rss < 64,
                  f"threaded churn {tag}: collection after "
                  f"spawn, peak RSS {rss:.1f} MiB",
                  f"{got.returncode} {got.stdout!r}")
        check(outputs["syscall"] == outputs["libc"]
              == outputs["self"],
              "threaded output identical across runtimes")

        # Stop-the-world: worker live data only on its
        # stack while main collects; slot reuse x300.
        for tag, builder in (
                ("syscall", lambda s, e: build_stage0(s, e)),
                ("libc", lambda s, e: build_stage0(s, e, True)),
                ("self", lambda s, e: build_self(
                    gen1, s, e, tmp, f"stw-{tag}"))):
            exe = tmp / f"stw-{tag}"
            builder(stw, exe)
            got, rss = run_measured([str(exe)])
            check(got.returncode == 0
                  and got.stdout.strip().endswith("done")
                  and rss < 96,
                  f"stw sleeping worker {tag}: intact, "
                  f"peak RSS {rss:.1f} MiB",
                  f"{got.returncode} {got.stdout!r}")

        # Large live set + churn: coalescing, splitting
        # coalesced runs, and trailing trim must keep
        # every live object intact across collections.
        # (Regression: stale granule entries in a trimmed
        # trailing region once sent mark walks into
        # payload bytes and segfaulted the gen-1 compile.)
        for tag, builder in (
                ("syscall", lambda s, e: build_stage0(s, e)),
                ("libc", lambda s, e: build_stage0(s, e, True)),
                ("self", lambda s, e: build_self(
                    gen1, s, e, tmp, f"biglive-{tag}"))):
            exe = tmp / f"biglive-{tag}"
            builder(biglive, exe)
            got, rss = run_measured([str(exe)])
            check(got.returncode == 0
                  and "\n0\nkeep-59999-value-padding-padding\n"
                  in got.stdout and rss < 96,
                  f"big live set churn {tag}: intact, "
                  f"peak RSS {rss:.1f} MiB",
                  f"{got.returncode} {got.stdout!r}")

        # Page return after dropping a large live set.
        for tag, cc in (("syscall", False), ("libc", True)):
            exe = tmp / f"compact-{tag}"
            build_stage0(compact, exe, cc)
            rc, out, peak, tail = run_rss_series(exe)
            check(rc == 0 and peak > 48 and tail < peak * 0.55,
                  f"page return {tag}: RSS {peak:.1f} -> "
                  f"{tail:.1f} MiB after drop+churn",
                  f"rc={rc} peak={peak:.1f} tail={tail:.1f} "
                  f"{out!r}")

        # Differential examples across the three runtimes.
        for name in ("hello", "fibonacci", "inheritance",
                     "generic_structs", "contracts_generators"):
            src = ROOT / "examples" / f"{name}.yev"
            results = []
            for tag, builder in (
                    ("syscall",
                     lambda s, e: build_stage0(s, e)),
                    ("libc",
                     lambda s, e: build_stage0(s, e, True)),
                    ("self", lambda s, e: build_self(
                        gen1, s, e, tmp, f"ex-{name}"))):
                exe = tmp / f"ex-{name}-{tag}"
                builder(src, exe)
                r = subprocess.run([str(exe)],
                                   capture_output=True,
                                   text=True, timeout=120)
                results.append((r.returncode, r.stdout))
            check(results[0] == results[1] == results[2],
                  f"differential example: {name}",
                  f"{results!r}")

        # Stage 0 AArch64: real collector, assembles.
        for src, tag in ((churn, "churn"), (threaded, "threaded")):
            emit = subprocess.run(
                [str(YEVC), "emit-asm-aarch64", str(src)],
                capture_output=True, text=True, timeout=600)
            ok = emit.returncode == 0 \
                and "yev_gc_collect:\n" in emit.stdout \
                and "yev_gc_thread_register:\n" in emit.stdout \
                and "bl calloc" not in emit.stdout \
                and "bl malloc" not in emit.stdout
            detail = emit.stderr
            if ok:
                asm = tmp / f"{tag}-a64.s"
                asm.write_text(emit.stdout)
                cc = subprocess.run(
                    ["clang", "--target=aarch64-linux-gnu", "-c",
                     str(asm), "-o", str(tmp / f"{tag}-a64.o")],
                    capture_output=True, text=True, timeout=300)
                ok = cc.returncode == 0
                detail = cc.stdout + cc.stderr
            check(ok, f"aarch64 stage0 {tag} assembles with "
                      f"real collector", detail)

        # Self AArch64 translation: collector stubbed,
        # assembles (named remainder, not hidden).
        emit = subprocess.run(
            [str(gen1), "--aarch64", str(threaded)],
            capture_output=True, text=True, timeout=600)
        ok = emit.returncode == 0 \
            and "yev_gc_collect:\n    ret\n" in emit.stdout
        detail = emit.stderr
        if ok:
            asm = tmp / "threaded-self-a64.s"
            asm.write_text(emit.stdout)
            cc = subprocess.run(
                ["clang", "--target=aarch64-linux-gnu", "-c",
                 str(asm), "-o",
                 str(tmp / "threaded-self-a64.o")],
                capture_output=True, text=True, timeout=300)
            ok = cc.returncode == 0
            detail = cc.stdout + cc.stderr
        check(ok, "aarch64 self translation assembles "
                  "(GC stubbed)", detail)

        # Fixed point with the new runtime text.
        gen1_asm = tmp / "gen1.s"
        got1, rss1 = run_measured(
            [str(gen1), str(ROOT / "selfhost" / "compiler.yev"),
             str(gen1_asm)], timeout=900)
        gen2 = tmp / "gen2"
        cc = subprocess.run(
            ["cc", "-nostdlib", "-static", str(gen1_asm),
             "-o", str(gen2)],
            capture_output=True, text=True, timeout=600)
        gen2_asm = tmp / "gen2.s"
        got2, rss2 = run_measured(
            [str(gen2), str(ROOT / "selfhost" / "compiler.yev"),
             str(gen2_asm)], timeout=900)
        identical = gen1_asm.exists() and gen2_asm.exists() \
            and gen1_asm.read_bytes() == gen2_asm.read_bytes()
        size = gen1_asm.stat().st_size if gen1_asm.exists() else 0
        check(got1.returncode == 0 and cc.returncode == 0
              and got2.returncode == 0 and identical,
              f"fixed point byte-identical ({size} bytes, "
              f"gen1 peak {rss1:.1f} MiB, "
              f"gen2 peak {rss2:.1f} MiB)",
              f"gen1={got1.returncode} cc={cc.returncode} "
              f"gen2={got2.returncode} identical={identical} "
              f"{cc.stderr[:400]}")

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
