#!/usr/bin/env python3
"""Closure batch 8: arena freeing (conservative GC).

Checks that allocation churn far beyond the GC threshold
keeps live data intact and peak RSS bounded, through both
allocators: Stage 0's syscall runtime (gen-1) and the
self compiler's emitted runtime (gen-2 programs). Also
differential-runs examples through Stage 0 vs the self
compiler, exercises the threaded path (collection
disabled after spawn), and verifies the AArch64
translation still assembles with the collector stubbed.

Peak RSS is the child's ru_maxrss. Sequential; set
TMPDIR under target/ when memory is tight.
"""
import os
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []

STRESS = """
struct Node {
    name: String,
    vals: List<Int>,
    next: Int
}
fn churn(n: Int) -> Int {
    var total: Int = 0;
    var i: Int = 0;
    while i < n {
        var s: String = "garbage-";
        s = s + to_string(i);
        s = s + "-padding-padding-padding-padding";
        var xs: List<Int> = [i, i + 1, i + 2, i + 3];
        var node: Node = Node { name: s, vals: xs, next: i };
        total = total + node.name.len() + node.vals[3];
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
    var round: Int = 0;
    var acc: Int = 0;
    while round < 12 {
        acc = acc + churn(60000);
        acc = acc + keep[round * 100].len();
        round = round + 1;
    }
    var bad: Int = 0;
    i = 0;
    while i < 2000 {
        let want: String = "keep-" + to_string(i) + "-value";
        if keep[i] != want {
            bad = bad + 1;
        }
        i = i + 1;
    }
    println(acc);
    println(bad);
    println(keep[0]);
    println(keep[1999]);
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
    """Run one child; peak RSS from wait4 rusage (that
    child only, not a high-water mark over all children)."""
    import os as _os
    import signal
    import time
    rfd, wfd = _os.pipe()
    pid = _os.fork()
    if pid == 0:
        _os.dup2(wfd, 1)
        _os.dup2(wfd, 2)
        _os.close(rfd)
        _os.close(wfd)
        _os.execv(cmd[0], cmd)
    _os.close(wfd)
    chunks = []
    deadline = time.time() + timeout
    _os.set_blocking(rfd, False)
    status = None
    rusage = None
    while True:
        try:
            data = _os.read(rfd, 65536)
            if data:
                chunks.append(data)
        except BlockingIOError:
            pass
        wpid, st, ru = _os.wait4(pid, _os.WNOHANG)
        if wpid == pid:
            status, rusage = st, ru
            break
        if time.time() > deadline:
            _os.kill(pid, signal.SIGKILL)
            _, status, rusage = _os.wait4(pid, 0)
            break
        time.sleep(0.02)
    while True:
        try:
            data = _os.read(rfd, 65536)
        except BlockingIOError:
            break
        if not data:
            break
        chunks.append(data)
    _os.close(rfd)
    rc = _os.waitstatus_to_exitcode(status)
    return (Result(rc, b"".join(chunks).decode(errors="replace")),
            rusage.ru_maxrss / 1024.0, 0.0)


def build_stage0(src, exe):
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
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
            prefix="yev-arena-",
            dir=os.environ.get("TMPDIR")) as td:
        tmp = Path(td)
        stress = tmp / "gc_stress.yev"
        stress.write_text(STRESS)

        exe0 = tmp / "stress-stage0"
        build_stage0(stress, exe0)
        got0, rss0, _ = run_measured([str(exe0)])
        check(got0.returncode == 0 and "\n0\nkeep-0-value\n"
              "keep-1999-value\n" in got0.stdout,
              "stage0 GC stress live data intact",
              f"{got0.returncode} {got0.stdout} {got0.stderr}")
        check(rss0 < 256,
              f"stage0 GC stress peak RSS bounded ({rss0:.1f} MiB)",
              f"{rss0:.1f} MiB")

        gen1 = tmp / "gen1"
        build_stage0(ROOT / "selfhost" / "compiler.yev", gen1)
        exe1 = tmp / "stress-self"
        build_self(gen1, stress, exe1, tmp, "stress-self")
        got1, rss1, _ = run_measured([str(exe1)])
        check(got1.returncode == 0
              and got1.stdout == got0.stdout,
              "self-runtime GC stress matches Stage 0",
              f"{got1.returncode} {got1.stdout} {got1.stderr}")
        check(rss1 < 256,
              f"self-runtime GC stress peak RSS bounded "
              f"({rss1:.1f} MiB)", f"{rss1:.1f} MiB")

        # Differential examples (threaded one exercises the
        # collection-disabled-after-spawn path).
        for name in ("hello", "fibonacci", "inheritance",
                     "generic_structs",
                     "contracts_generators"):
            src = ROOT / "examples" / f"{name}.yev"
            e0 = tmp / f"ex0-{name}"
            build_stage0(src, e0)
            r0 = subprocess.run([str(e0)], capture_output=True,
                                text=True, timeout=120)
            e1 = tmp / f"ex1-{name}"
            build_self(gen1, src, e1, tmp, f"ex1-{name}")
            r1 = subprocess.run([str(e1)], capture_output=True,
                                text=True, timeout=120)
            check(r0.returncode == r1.returncode
                  and r0.stdout == r1.stdout,
                  f"differential example: {name}",
                  f"stage0={r0.returncode} self={r1.returncode} "
                  f"{r0.stdout!r} vs {r1.stdout!r} {r1.stderr}")

        # Threaded path: collection disables itself at
        # spawn; churn in both threads must stay correct.
        threaded = tmp / "threaded.yev"
        threaded.write_text("""
fn churn(n: Int) -> Int {
    var total: Int = 0;
    var i: Int = 0;
    while i < n {
        var s: String = "t-" + to_string(i)
            + "-padding-padding-padding";
        total = total + s.len();
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    let worker = spawn(|| -> Int {
        return churn(80000);
    });
    let mine: Int = churn(80000);
    let theirs: Int = worker.join();
    println(mine);
    println(theirs);
    println(mine == theirs);
    return 0;
}
""")
        t0 = tmp / "threaded-stage0"
        build_stage0(threaded, t0)
        r0 = subprocess.run([str(t0)], capture_output=True,
                            text=True, timeout=300)
        t1 = tmp / "threaded-self"
        build_self(gen1, threaded, t1, tmp, "threaded-self")
        r1 = subprocess.run([str(t1)], capture_output=True,
                            text=True, timeout=300)
        check(r0.returncode == 0 and r1.returncode == 0
              and r0.stdout == r1.stdout
              and r0.stdout.strip().endswith("true"),
              "threaded churn differential (GC disabled "
              "after spawn)",
              f"stage0={r0.returncode} {r0.stdout!r} "
              f"self={r1.returncode} {r1.stdout!r} {r1.stderr}")

        # AArch64 translation assembles (collector stubbed).
        a64 = subprocess.run(
            [str(gen1), "--aarch64", str(stress)],
            capture_output=True, text=True, timeout=600)
        ok = a64.returncode == 0 and "yev_gc_collect:" in a64.stdout
        detail = a64.stderr
        if ok:
            asm = tmp / "stress-a64.s"
            asm.write_text(a64.stdout)
            cc = subprocess.run(
                ["clang", "--target=aarch64-linux-gnu", "-c",
                 str(asm), "-o", str(tmp / "stress-a64.o")],
                capture_output=True, text=True, timeout=300)
            ok = cc.returncode == 0
            detail = cc.stdout + cc.stderr
        check(ok, "aarch64 translation assembles (GC stubbed)",
              detail)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
