#!/usr/bin/env python3
"""Closure37 regression checks: black screen + severe hang.

Root cause (v1.2.2 on device): the outline-font table in
std/gfx.yev was five functions each concatenating ~200 string
literals, joined by a runtime concatenation — evaluated on
EVERY glyph drawn. String `+` copies the growing string, so
one glyph cost ~15 ms on the host and a full frame seconds;
the bridge also locked the ANativeWindow before generating
the frame, so the compositor showed black the whole time,
and redraw/resize callbacks blocked the main thread on the
render mutex.

Fixes checked here:
1. Compiler folds literal `+` chains into one static string
   (src/yir.rs const_str_chain).
2. gfx_font_data is one literal-chain function; no
   gfx_font_data_N helpers remain; generator emits the same.
3. Text supersampling is 2x, downsample uses direct pixels.
4. Bridge generates the frame before ANativeWindow_lock,
   redraw-needed only marks dirty, resize is pending/applied
   by the bridge thread, window creation posts a background.
5. Behavioural: a literal-chain program prints the joined
   string; font data length is unchanged (78948).
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


yir = (ROOT / "src/yir.rs").read_text()
check("compiler folds literal string chains",
      "const_str_chain" in yir and "Inst::ConstStr(t, folded)" in yir)

gfx = (ROOT / "std/gfx.yev").read_text()
check("single gfx_font_data function",
      gfx.count("fn gfx_font_data()") == 1
      and "fn gfx_font_data_" not in gfx)
check("text supersampling is 2x", "let ss = 2;" in gfx)
check("downsample direct pixel access",
      "cover.pixels[row0]" in gfx)

gen = (ROOT / "scripts/gen_font_data.py").read_text()
check("generator emits single literal-chain function",
      "gfx_font_data_{f}" not in gen)

bridge = (ROOT / "android/yev_android_bridge.c").read_text()
frame_at = bridge.index("_YEVyev__android__frame(g.app, fw, fh)")
lock_at = bridge.index("ANativeWindow_lock(g.window, &buffer, NULL)",
                        frame_at - 2000)
check("frame generated before window lock", frame_at < lock_at)
redraw = bridge[bridge.index("on_window_redraw_needed"):]
redraw = redraw[:redraw.index("\n}\n")]
check("redraw-needed does not render on main thread",
      "render_locked" not in redraw and "g.dirty = 1" in redraw)
check("resize deferred to bridge thread",
      # closure38-a packed the pending size into one atomic.
      "atomic_store(&g.pending_size" in bridge
      and "atomic_exchange(&g.pending_size" in bridge)
check("background posted on window creation",
      "Post a plain background immediately" in bridge)

yevc = ROOT / "target/release/yevc"
if yevc.exists():
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "fold.yev"
        src.write_text(
            'import "%s";\n'
            "fn main() -> Int {\n"
            '    println("مه" + "امي" + " " + "YEV");\n'
            "    println(gfx_font_data().len());\n"
            "    return 0;\n"
            "}\n" % (ROOT / "std/gfx.yev"))
        out = pathlib.Path(td) / "fold"
        build = subprocess.run(
            [str(yevc), "build", str(src), "-o", str(out), "--opt"],
            capture_output=True, text=True)
        check("fold program builds", build.returncode == 0)
        if build.returncode == 0:
            run = subprocess.run([str(out)], capture_output=True,
                                 text=True)
            lines = run.stdout.strip().splitlines()
            check("literal chain value correct",
                  lines[:1] == ["تطبيق خارجي YEV"])
            check("font data length unchanged",
                  lines[1:2] == ["78948"])
else:
    print("skip - yevc not built")

print(f"closure37 checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
