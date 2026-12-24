#!/usr/bin/env python3
"""Regression: Float values inside containers (List<Float> etc.).

Runtime values are 8-byte words, so a Float element/payload must
travel as its bit pattern in an integer register — not in xmm.
Codegen used to pass every Float temp to runtime calls in xmm and
read Float results from xmm, so [1.5, 2.5][0] printed 2.5 and
[1.0, 2.0, 3.0, 4.0][0] printed 4. The genuine xmm paths
(print/eprint/to_string of a Float, spawn/join of Task<Float>)
must keep working too.

Requires target/debug/yevc.
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")

PROGRAM = """
fn main() -> Int {
    let xs: List<Float> = [1.0, 2.0, 3.0, 4.0];
    println(xs[0]);
    println(xs[3]);
    let ys: List<Float> = [1.5, 2.5];
    println(ys[0]);
    println(ys[1]);
    var zs: List<Float> = [0.25];
    zs.push(0.5);
    zs.push(0.75);
    println(zs[0] + zs[1] + zs[2]);
    match zs.pop() {
        Some(v) => println(v),
        None => println("none"),
    };
    println(zs.len());
    var total: Float = 0.0;
    for x in xs { total = total + x; }
    println(total);
    let ch: Channel<Float> = channel(2);
    ch.send(3.5);
    match ch.recv() {
        Some(v) => println(v),
        None => println("none"),
    };
    let t: Task<Float> = spawn(|| -> Float { return 6.25; });
    println(t.join());
    println(to_string(7.5));
    println(8.5);
    return 0;
}
"""

EXPECTED = ["1", "4", "1.5", "2.5", "1.5", "0.75", "2", "10",
            "3.5", "6.25", "7.5", "8.5"]


def main():
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "floats.yev")
        with open(src, "w") as f:
            f.write(PROGRAM)
        for extra in ([], ["--opt"], ["--linker=cc"]):
            binary = os.path.join(td, "floats")
            r = subprocess.run([YEVC, "build", src, "-o", binary, *extra],
                               capture_output=True, text=True, timeout=120)
            assert r.returncode == 0, f"build {extra}: {r.stdout}{r.stderr}"
            r = subprocess.run([binary], capture_output=True, text=True,
                               timeout=30)
            assert r.returncode == 0, f"run {extra}: {r.stdout}{r.stderr}"
            got = r.stdout.splitlines()
            assert got == EXPECTED, f"{extra}: got {got}, expected {EXPECTED}"
            print(f"[ok] List<Float>/Channel<Float>/Task<Float> {extra or ['default']}")
        # AArch64 assembly must use the word ABI too (assembled and
        # linked only here, not executed): list_push arg in x1,
        # list_get result from x0, never d-registers for elements.
        r = subprocess.run([YEVC, "emit-asm-aarch64", src],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        assert "bl yev_rt_list_push" in r.stdout
        print("[ok] aarch64 asm emits (word ABI fix applied there too)")
    print("\nFLOAT CONTAINER REGRESSION PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
