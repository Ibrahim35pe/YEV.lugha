#!/usr/bin/env python3
"""Closure36-f regression checks: Android tap-crash root cause.

Root cause (v1.2.1, arm64): yev_rt_string_from stored the
seq pointer at [sp, 8], the slot holding saved x30 (LR);
`ret` jumped into the heap object. First call is the
state-path string in ANativeActivity_onCreate, so the app
exited the instant it was tapped. x86-64 twin was correct,
so every host test passed while the phone crashed.

Checks:
1. No AArch64 runtime function writes to [sp, 0..15]
   (saved x29/x30 slots) after `stp x29, x30, [sp, -N]!`.
2. yev_rt_string_from keeps the seq in callee-saved x21.
3. Build uses 16 KiB max-page-size; manifest declares
   extractNativeLibs; YevActivity loadLibrary present.
4. Optional APK argument: dex contains loadLibrary /
   YevActivity / nativeOsSettings, both libyev.so have
   LOAD align >= 16 KiB, DT_NEEDED subset of system libs,
   JNI + ANativeActivity_onCreate exports present, and no
   non-weak undefined symbol absent from API-21 bionic
   (when the NDK is available).
"""
import os
import pathlib
import re
import struct
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


# 1+2: runtime LR-slot audit
rt = (ROOT / "runtime/yev_rt_aarch64.s").read_text()
func, frame, hits = "?", None, []
for i, line in enumerate(rt.splitlines(), 1):
    s = line.strip()
    m = re.match(r"^([A-Za-z_.$][\w.$]*):", s)
    if m and not s.startswith(".L"):
        func = m.group(1)
    m = re.search(r"stp x29, x30, \[sp, -(\d+)\]!", s)
    if m:
        frame = int(m.group(1))
        continue
    m = re.search(
        r"\b(str|strb|strh|stp|stur)\b[^;]*\[sp(?:, (\d+))?\]",
        s)
    if m and frame:
        off = int(m.group(2) or 0)
        if off < 16 and "x29, x30" not in s:
            hits.append(f"{i}:{func}:{s}")
    if s == "ret":
        frame = None
check(f"no saved-LR slot writes in arm64 runtime {hits}",
      not hits)
check("string_from keeps seq in x21",
      "mov x21, x0" in rt and "str x0, [sp, 8]" not in rt)

# 3: build/manifest/java guards
build = (ROOT / "scripts/build_android_app.py").read_text()
check("16 KiB max-page-size in build",
      "max-page-size=16384" in build)
manifest = (ROOT / "android/app/AndroidManifest.xml").read_text()
check("extractNativeLibs declared",
      'android:extractNativeLibs="true"' in manifest)
check("lib_name meta-data yev",
      'android.app.lib_name' in manifest
      and 'android:value="yev"' in manifest)
java = (ROOT / "android/java/com/yev/tasks/"
        "YevActivity.java").read_text()
check("System.loadLibrary present",
      'System.loadLibrary("yev")' in java)
natives = re.findall(r"private native \w+ (\w+)\(", java)
check(f"java natives found {natives}", len(natives) == 7)

# 4: APK audit
if len(sys.argv) > 1:
    apk = sys.argv[1]
    z = zipfile.ZipFile(apk)
    names = z.namelist()
    dex = z.read("classes.dex")
    for needle in (b"loadLibrary", b"YevActivity",
                   b"nativeOsSettings", b"com/yev/tasks"):
        check(f"dex contains {needle.decode()}",
              needle in dex)
    for abi in ("arm64-v8a", "x86_64"):
        entry = f"lib/{abi}/libyev.so"
        check(f"{entry} in APK", entry in names)
        if entry not in names:
            continue
        so = z.read(entry)
        # ELF program headers: LOAD alignment
        e_phoff = struct.unpack_from("<Q", so, 32)[0]
        e_phentsize = struct.unpack_from("<H", so, 54)[0]
        e_phnum = struct.unpack_from("<H", so, 56)[0]
        aligns, needed = [], []
        dyn_off = None
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            p_type = struct.unpack_from("<I", so, off)[0]
            p_offset, p_vaddr = struct.unpack_from(
                "<QQ", so, off + 8)
            p_align = struct.unpack_from("<Q", so, off + 48)[0]
            if p_type == 1:
                aligns.append(p_align)
            if p_type == 2:
                dyn_off = p_offset
        check(f"{abi} LOAD align >= 16 KiB {aligns}",
              aligns and min(aligns) >= 16384)
        # dynamic strings for DT_NEEDED + exports via dynsym
        dyn = {}
        for i in range(64):
            tag, val = struct.unpack_from(
                "<qQ", so, dyn_off + i * 16)
            if tag == 0:
                break
            dyn.setdefault(tag, []).append(val)
        strtab = dyn[5][0]
        # vaddr->offset via first LOAD (vaddr==offset here
        # is not guaranteed; map properly)
        def v2o(vaddr):
            for i in range(e_phnum):
                off = e_phoff + i * e_phentsize
                if struct.unpack_from("<I", so, off)[0] != 1:
                    continue
                p_offset, p_vaddr = struct.unpack_from(
                    "<QQ", so, off + 8)
                p_filesz = struct.unpack_from(
                    "<Q", so, off + 32)[0]
                if p_vaddr <= vaddr < p_vaddr + p_filesz:
                    return p_offset + (vaddr - p_vaddr)
            return vaddr
        stroff = v2o(strtab)
        def cstr(o):
            end = so.index(b"\0", stroff + o)
            return so[stroff + o:end].decode()
        needed = [cstr(v) for v in dyn.get(1, [])]
        check(f"{abi} DT_NEEDED system-only {needed}",
              set(needed) <= {"liblog.so", "libandroid.so",
                              "libdl.so", "libc.so",
                              "libm.so"})
        symtab = v2o(dyn[6][0])
        syment = dyn[11][0]
        # symbol count from DT_HASH nchain
        hash_off = v2o(dyn[4][0])
        nsyms = struct.unpack_from("<I", so, hash_off + 4)[0]
        exported, undefined = set(), []
        for i in range(nsyms):
            st_name, st_info, _, st_shndx, st_value, _ = \
                struct.unpack_from(
                    "<IBBHQQ", so, symtab + i * syment)
            if not st_name:
                continue
            name = cstr(st_name)
            if st_shndx != 0 and st_value:
                exported.add(name)
            elif st_shndx == 0:
                undefined.append(
                    (name, st_info >> 4))  # bind: 1=G,2=WEAK
        required = {"ANativeActivity_onCreate"} | {
            f"Java_com_yev_tasks_YevActivity_{n}"
            for n in natives}
        check(f"{abi} JNI exports present "
              f"{sorted(required - exported)}",
              required <= exported)
        weak = sorted(n for n, b in undefined if b == 2)
        print(f"info - {abi} weak undefined: {weak}")
        # non-weak undefined vs API-21 bionic stubs
        android = os.environ.get(
            "ANDROID_HOME",
            os.path.expanduser("~/Android/sdk"))
        triple = {"arm64-v8a": "aarch64-linux-android",
                  "x86_64": "x86_64-linux-android"}[abi]
        stub_dir = os.path.join(
            android,
            "ndk/26.3.11579264/toolchains/llvm/prebuilt/"
            "linux-x86_64/sysroot/usr/lib", triple, "21")
        nm = os.path.join(
            android,
            "ndk/26.3.11579264/toolchains/llvm/prebuilt/"
            "linux-x86_64/bin/llvm-nm")
        if os.path.isdir(stub_dir) and os.path.exists(nm):
            avail = set()
            for lib in ("libc.so", "liblog.so",
                        "libandroid.so", "libdl.so",
                        "libm.so"):
                out = subprocess.run(
                    [nm, "-D", os.path.join(stub_dir, lib)],
                    capture_output=True, text=True).stdout
                for line in out.splitlines():
                    parts = line.split()
                    if len(parts) >= 3:
                        avail.add(parts[2].split("@")[0])
            missing = sorted(
                n for n, b in undefined
                if b != 2 and n not in avail)
            check(f"{abi} non-weak undefined in API21 "
                  f"bionic {missing}", not missing)

print(f"closure36: {len(fails)} failures")
sys.exit(1 if fails else 0)
