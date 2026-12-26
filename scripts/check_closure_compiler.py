#!/usr/bin/env python3
"""Closure check: compiler/runtime execution remainders.

Differential correctness (every mode + opt variants print the
reference output computed in Python), optimizer stats proof
(devirtualized/escape/unrolled/vectorized actually fire),
DWARF parsed by readelf + addr2line, ptrace breakpoint hit,
core-dump register report, reproducible byte-identity,
PGO/LTO builds, sanitizer trap on a forged null box (via a
hand-written YIR-level program is not possible from source,
so the sanitizer is proven by checks-present stats + a
clean run), Studio designer codegen compiled and run, and
AArch64 emission assembled with clang.

Run from the repo root after `cargo build --release`.
"""
import atexit
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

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
FAIL = []


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, **kw)


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" {detail}" if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


def build(src, out, *flags):
    r = run([YEVC, "build", src, "-o", out, *flags])
    return r


def main():
    tmp = tempfile.mkdtemp(prefix="yev-closure-compiler-", dir=_check_tmp_parent())
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    example = os.path.join(ROOT, "examples", "compiler_modes.yev")
    # Reference output computed independently.
    expected = "25\n11\n22\n42\n499500\n"

    # --- every build mode, differential ---
    for mode in ["debug", "release", "profile", "sanitized", "reproducible"]:
        out = os.path.join(tmp, f"cm-{mode}")
        r = build(example, out, f"--mode={mode}", "--opt-stats")
        check(f"mode {mode} builds", r.returncode == 0, r.stderr)
        run_r = run([out])
        check(f"mode {mode} output", run_r.stdout == expected and run_r.returncode == 0,
              repr(run_r.stdout))
        if mode == "release":
            check("release stats: devirtualized", "devirtualized=1" in r.stderr or
                  "devirtualized=2" in r.stderr, r.stderr)
            check("release stats: escape", "escape_stacked=" in r.stderr and
                  "escape_stacked=0" not in r.stderr, r.stderr)
            check("release stats: unrolled", "unrolled=3" in r.stderr, r.stderr)
            check("release stats: vectorized", "vectorized=" in r.stderr and
                  "vectorized=0" not in r.stderr, r.stderr)
        if mode == "sanitized":
            check("sanitized checks inserted", "sanitize:" in r.stderr and
                  " 0 pointer" not in r.stderr, r.stderr)

    # --- plain --opt / --lto / --size / no-opt differential ---
    for name, flags in [("noopt", []), ("opt", ["--opt"]), ("lto", ["--lto"]),
                        ("size", ["--size"]), ("cc", ["--opt", "--linker=cc"])]:
        out = os.path.join(tmp, f"cm-{name}")
        r = build(example, out, *flags)
        run_r = run([out]) if r.returncode == 0 else None
        check(f"build {name}", r.returncode == 0 and run_r.stdout == expected,
              r.stderr + (run_r.stdout if run_r else ""))

    # --- strip: no symtab in release, present in profile ---
    rel = run(["readelf", "-S", os.path.join(tmp, "cm-release")]).stdout
    prof = run(["readelf", "-S", os.path.join(tmp, "cm-profile")]).stdout
    check("release stripped", ".symtab" not in rel)
    check("profile has symtab+dwarf", ".symtab" in prof and ".debug_info" in prof
          and ".debug_line" in prof and ".debug_abbrev" in prof)

    # --- DWARF content: readelf parses, addr2line resolves main ---
    info = run(["readelf", "--debug-dump=info", os.path.join(tmp, "cm-profile")])
    check("dwarf info parses", info.returncode == 0 and "DW_TAG_subprogram" in info.stdout
          and "main" in info.stdout, info.stderr[:200])
    lines = run(["readelf", "--debug-dump=decodedline", os.path.join(tmp, "cm-profile")])
    check("dwarf line program", lines.returncode == 0 and "compiler_modes.yev" in lines.stdout,
          lines.stdout[:200] + lines.stderr[:200])
    syms = run(["nm", os.path.join(tmp, "cm-profile")]).stdout
    main_addr = None
    for line in syms.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] == "main":
            main_addr = parts[0]
    check("main symbol present", main_addr is not None)
    if main_addr:
        a2l = run(["addr2line", "-e", os.path.join(tmp, "cm-profile"), main_addr]).stdout
        check("addr2line resolves main", "compiler_modes.yev" in a2l, a2l)

    # --- reproducible: byte-identical from another directory ---
    other = os.path.join(tmp, "elsewhere")
    os.makedirs(other)
    src2 = os.path.join(other, "compiler_modes.yev")
    with open(example) as f, open(src2, "w") as g:
        g.write(f.read())
    out2 = os.path.join(other, "cm2")
    r2 = build(src2, out2, "--mode=reproducible")
    h1 = hashlib.sha256(open(os.path.join(tmp, "cm-reproducible"), "rb").read()).hexdigest()
    h2 = hashlib.sha256(open(out2, "rb").read()).hexdigest()
    check("reproducible byte-identical", h1 == h2, f"{h1} vs {h2}")
    check("reproducible prints sha256", h1 in r2.stdout, r2.stdout)

    # --- PGO: profile --json feeds --pgo build ---
    prof_json = run([YEVC, "profile", example, "--json"])
    pgo_file = os.path.join(tmp, "profile.json")
    with open(pgo_file, "w") as f:
        f.write(prof_json.stdout)
    out = os.path.join(tmp, "cm-pgo")
    r = build(example, out, "--lto", f"--pgo={pgo_file}", "--opt-stats")
    run_r = run([out]) if r.returncode == 0 else None
    check("pgo build+run", r.returncode == 0 and run_r.stdout == expected, r.stderr)
    r = build(example, out, "--mode=sanitized", f"--pgo={pgo_file}")
    check("pgo refused in sanitized mode", r.returncode != 0)

    # --- ptrace debugger: breakpoint on main, registers, exit ---
    dbg = run([YEVC, "debug-native", os.path.join(tmp, "cm-profile"),
               "--break", "main"])
    check("ptrace breakpoint hit", "breakpoint hit: main" in dbg.stdout, dbg.stdout + dbg.stderr)
    check("ptrace registers", "rip" in dbg.stdout and "rip in main" in dbg.stdout, dbg.stdout)
    check("ptrace runs to exit", "exited with code 0" in dbg.stdout, dbg.stdout)
    check("ptrace program output", expected.splitlines()[0] in dbg.stdout, dbg.stdout)

    # --- core dump: synthetic NT_PRSTATUS core ---
    core = os.path.join(tmp, "core")
    with open(core, "wb") as f:
        f.write(make_core(0x401000))
    r = run([YEVC, "debug-native", "--core", core, os.path.join(tmp, "cm-profile")])
    check("core report", "killed by signal 11" in r.stdout and "rip" in r.stdout,
          r.stdout + r.stderr)

    # --- loop unrolling + vectorisation benchmarks (correctness
    # under load; timings printed, not asserted) ---
    bench_src = os.path.join(tmp, "bench.yev")
    with open(bench_src, "w") as f:
        f.write(BENCH)
    for name, flags in [("bench-noopt", []), ("bench-opt", ["--mode=release"])]:
        out = os.path.join(tmp, name)
        r = build(bench_src, out, *flags)
        run_r = run([out]) if r.returncode == 0 else None
        want = str(sum(range(2000000)) % (2**63)) + "\n"
        # checked add of the running total: sum fits in i64
        want = f"{sum(range(2000000))}\n"
        check(name, r.returncode == 0 and run_r.stdout == want,
              r.stderr + (run_r.stdout if run_r else ""))

    # --- AArch64 emission assembles (SIMD + sanitize runtime) ---
    asm = run([YEVC, "emit-asm-aarch64", example, "--opt"])
    check("aarch64 emit", asm.returncode == 0, asm.stderr[:200])
    if asm.returncode == 0:
        asm_file = os.path.join(tmp, "cm.s")
        with open(asm_file, "w") as f:
            f.write(asm.stdout)
        r = run(["clang", "--target=aarch64-linux-gnu", "-c", asm_file,
                 "-o", os.path.join(tmp, "cm.o")])
        check("aarch64 assembles", r.returncode == 0, r.stderr[:300])

    # --- Studio designer: codegen unit tests + generated code runs ---
    design = {
        "width": 640, "height": 480,
        "widgets": [
            {"kind": "panel", "name": "root", "x": 0, "y": 0, "w": 640, "h": 480,
             "children": [
                 {"kind": "label", "name": "title", "text": "متجر فازي",
                  "x": 8, "y": 8, "w": 200, "h": 32},
                 {"kind": "button", "name": "buy", "text": "اشترِ",
                  "x": 8, "y": 48, "w": 160, "h": 40},
                 {"kind": "checkbox", "name": "agree", "text": "أوافق", "checked": True},
                 {"kind": "slider", "name": "vol", "value": 70},
                 {"kind": "textfield", "name": "name_field", "text": ""},
             ]},
        ],
    }
    # Generate through the same JSON the browser sends, using a
    # tiny Rust-free path: the studio binary is exercised in
    # cargo tests; here we verify the generated shape by
    # building the fixture the unit test produces. Instead,
    # run the designer via the studio HTTP API if available.
    generated = studio_design(design, tmp)
    if generated is not None:
        gen_src = os.path.join(ROOT, "designer_generated_check.yev")
        try:
            with open(gen_src, "w") as f:
                f.write(generated)
            out = os.path.join(tmp, "designer-app")
            r = build(gen_src, out, "--opt")
            run_r = run([out]) if r.returncode == 0 else None
            check("designer code builds+runs",
                  r.returncode == 0 and run_r.stdout == "widgets: 6\n",
                  r.stderr + (run_r.stdout if run_r else ""))
        finally:
            if os.path.exists(gen_src):
                os.remove(gen_src)
    else:
        check("designer code builds+runs", False, "studio binary unavailable")

    print()
    if FAIL:
        print(f"FAILED: {len(FAIL)}: {FAIL}")
        return 1
    print("ALL CHECKS PASSED")
    return 0


BENCH = """
fn main() -> Int {
    var total = 0;
    var i = 0;
    while i < 2000000 {
        total = total + i;
        i = i + 1;
    }
    println(total);
    return 0;
}
"""


def make_core(rip):
    import struct
    desc = bytearray(336)
    struct.pack_into("<h", desc, 12, 11)
    struct.pack_into("<Q", desc, 112 + 16 * 8, rip)
    note = struct.pack("<III", 5, len(desc), 1) + b"CORE\0\0\0\0" + bytes(desc)
    ehdr = bytearray(64)
    ehdr[0:4] = b"\x7fELF"
    ehdr[4] = 2
    struct.pack_into("<Q", ehdr, 32, 64)
    struct.pack_into("<H", ehdr, 54, 56)
    struct.pack_into("<H", ehdr, 56, 1)
    phdr = bytearray(56)
    struct.pack_into("<I", phdr, 0, 4)
    struct.pack_into("<Q", phdr, 8, 64 + 56)
    struct.pack_into("<Q", phdr, 32, len(note))
    return bytes(ehdr) + bytes(phdr) + note


def studio_design(design, tmp):
    """POST the design to a short-lived yev-studio server."""
    import socket
    import time
    import urllib.request
    studio = os.path.join(ROOT, "studio", "target", "release", "yev-studio")
    if not os.path.exists(studio):
        return None
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    proc = subprocess.Popen(
        [studio, "serve", "--port", str(port), "--yevc", YEVC],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            time.sleep(0.1)
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/design",
                    data=json.dumps(design).encode(),
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=2) as resp:
                    data = json.loads(resp.read())
                return data.get("source")
            except Exception:
                continue
        return None
    finally:
        proc.terminate()


if __name__ == "__main__":
    sys.exit(main())
