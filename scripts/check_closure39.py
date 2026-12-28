#!/usr/bin/env python3
"""Closure39-a regression checks: stale-yevc build gate.

Root cause (batch39): the APK was built with a stale yevc
(Dec 27 15:25) embedding the pre-fix runtime, so the
closure36-f string_from fix in source never reached the
phone: `str x0, [sp, #8]` overwrote saved LR (x30) and
`ret` jumped into the heap object. yevc embeds runtime/*.s
via include_str!, so binary freshness is part of the build.

Checks:
1. scripts/build_android_app.py refuses a yevc not newer
   than runtime/*.s + src/codegen*.rs (stale, equal-mtime
   and missing-source cases), and accepts a fresh one.
2. Its emitted-asm assert accepts the fixed string_from
   (stp x29,x30,[sp,-48]! frame, seq in x21), refuses the
   pre-fix LR collision in both `[sp, 8]` and `[sp, #8]`
   spellings, refuses a missing string_from, scopes the
   collision check to string_from, and skips x86_64.
3. The real runtime/yev_rt_aarch64.s passes the assert.
4. src/mobile_tools.rs carries the same gate (freshness +
   asm assert wired into the build) and the
   -Wl,-z,max-page-size=16384 clang flag; the Python build
   keeps its flag too.
5. Info only: freshness of target/debug/yevc if present
   (the build paths themselves refuse a stale binary).
"""
import importlib.util
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


spec = importlib.util.spec_from_file_location(
    "build_android_app", ROOT / "scripts/build_android_app.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def refuses(fn):
    try:
        fn()
    except SystemExit:
        return True
    return False


# 1: freshness gate against a synthetic tree
with tempfile.TemporaryDirectory() as td:
    root = pathlib.Path(td)
    (root / "runtime").mkdir()
    (root / "src").mkdir()
    rt = root / "runtime/yev_rt_aarch64.s"
    cg = root / "src/codegen_aarch64.rs"
    rt.write_text("yev_rt_string_from:\n    ret\n")
    cg.write_text("// codegen\n")
    yevc = root / "yevc"
    yevc.write_bytes(b"\x7fELF")
    base = 1_700_000_000
    for p in (rt, cg):
        os.utime(p, (base, base))
    os.utime(yevc, (base + 10, base + 10))
    check("fresh yevc accepted",
          not refuses(lambda: build.assert_yevc_fresh(
              str(yevc), str(root))))
    os.utime(rt, (base + 20, base + 20))
    check("yevc older than runtime/*.s refused",
          refuses(lambda: build.assert_yevc_fresh(
              str(yevc), str(root))))
    os.utime(rt, (base, base))
    os.utime(cg, (base + 10, base + 10))  # equal to yevc
    check("yevc equal-mtime with codegen*.rs refused",
          refuses(lambda: build.assert_yevc_fresh(
              str(yevc), str(root))))
    check("missing yevc refused",
          refuses(lambda: build.assert_yevc_fresh(
              str(root / "nope"), str(root))))
    empty = root / "empty"
    empty.mkdir()
    check("no runtime/codegen sources refused",
          refuses(lambda: build.assert_yevc_fresh(
              str(yevc), str(empty))))

# 2: emitted-asm assert
FIXED = """    .globl yev_rt_string_from
yev_rt_string_from:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x21, [sp, 32]
    mov x0, 24
    bl yev_rt_alloc_zero
    mov x21, x0
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_string_concat
yev_rt_string_concat:
    str x0, [sp, 8]
    ret
"""
check("fixed string_from accepted (collision scoped)",
      not refuses(lambda: build.assert_fixed_string_from(
          FIXED, "arm64-v8a")))
for spelling in ("[sp, 8]", "[sp, #8]", "[sp,#8]"):
    prefix = FIXED.replace("mov x21, x0",
                           f"str x0, {spelling}")
    check(f"pre-fix `str x0, {spelling}` refused",
          refuses(lambda p=prefix:
                  build.assert_fixed_string_from(
                      p, "arm64-v8a")))
check("missing string_from refused",
      refuses(lambda: build.assert_fixed_string_from(
          "main:\n    ret\n", "arm64-v8a")))
check("x86_64 asm skipped",
      not refuses(lambda: build.assert_fixed_string_from(
          "yev_rt_string_from:\n    ret\n", "x86_64")))

# 3: the real runtime passes its own gate
rt_text = (ROOT / "runtime/yev_rt_aarch64.s").read_text()
check("real runtime string_from is the fixed pattern",
      not refuses(lambda: build.assert_fixed_string_from(
          rt_text, "arm64-v8a")))

# 4: both build paths carry gate + 16 KiB flag
py_src = (ROOT / "scripts/build_android_app.py").read_text()
rs_src = (ROOT / "src/mobile_tools.rs").read_text()
check("python build: freshness gate wired",
      "assert_yevc_fresh()" in py_src)
check("python build: asm assert wired",
      "assert_fixed_string_from(f.read(), abi)" in py_src)
check("python build: 16 KiB max-page-size",
      "-Wl,-z,max-page-size=16384" in py_src)
check("mobile_tools: freshness gate wired",
      "assert_yevc_fresh(dir)?" in rs_src)
check("mobile_tools: asm assert wired",
      "assert_fixed_string_from(asm, abi)?" in rs_src)
check("mobile_tools: 16 KiB max-page-size in clang line",
      '"-Wl,-z,max-page-size=16384".to_string()' in rs_src)
check("mobile_tools: gate covers runtime + codegen",
      "runtime/yev_rt_aarch64.s" in rs_src
      and "src/codegen_aarch64.rs" in rs_src)

# 5: info only
yevc = ROOT / "target/debug/yevc"
if yevc.is_file():
    try:
        build.assert_yevc_fresh(str(yevc), str(ROOT))
    except SystemExit as e:
        print(f"info - target/debug/yevc is stale: {e}")
else:
    print("info - no target/debug/yevc in this tree")

print(f"closure39: {len(fails)} failures")
sys.exit(1 if fails else 0)
