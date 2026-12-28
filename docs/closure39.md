# Closure batch 39 — same exit, root cause found

Ibrahim: v1.2.5 still exits on tap (Samsung SM-A315F).

## Root cause (emulation evidence)
Unicorn AArch64 emulation of shipped v1.2.5 libyev.so:
ANativeActivity_onCreate dies on first yev_rt_string_from —
`str x0,[sp,#8]` overwrites saved LR, ret jumps into heap.
Fix existed in source since closure36-f (c24f1f3) but APK was
emitted by stale target/debug/yevc (Dec 27 15:25, pre-fix)
embedding old runtime via include_str!. Packaging/dex/JNI/
manifest/symbols/TLS all audited clean.

## Fixes
- Build gate: build_android_app.py + mobile_tools refuse stale
  yevc, assert fixed string_from asm; 16KiB page size in
  mobile_tools. scripts/check_closure39.py.
- Runtime: depth_enter x30 save, gc_collect x18 untouched,
  x21/x26 clobbers, io_stat offsets (bionic size48/mtim88).
- Bridge: JNI local-ref leaks, detach, null guards,
  on_destroy nulls, panic/die to logcat (weak sink).

## Deliverable
APK v1.2.6 vc8 rebuilt with fresh yevc; disasm verified
stp x29,x30,[sp,-0x30]! + mov x21,x0 in string_from.
Phone verdict pending Ibrahim. Not pushed.
