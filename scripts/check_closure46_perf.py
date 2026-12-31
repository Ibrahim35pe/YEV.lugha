#!/usr/bin/env python3
"""Closure46-perf: frame cost fixes after the ANR fix.

Audit C measured an 810x1800 frame at 146ms host (phone est.
0.5-1.5s): text supersampling ~75% with no glyph cache,
canvas new+clear double fill, letterbox re-dirty causing
perpetual redraw, touch MOVE always REDRAW, bilinear blit
per pixel with no fast path.

Fixes verified here (source-level; host frame harness
numbers are in docs/closure46-perf.md):
- bridge letterbox re-dirties only on a pending resize,
  fills only the bars, blits via 1:1 / integer / integer-
  weight bilinear fast paths (both bridge copies);
- std/gfx label coverage cache (sparse alpha, colour/clip
  at blit, pixel-identical), canvas ensure_size reuse,
  List.resize pre-sizing in checker/YIR/all three runtimes;
- mobile_ui mui_render_over (no double background fill),
  mui_touch_move_visual, mui_index fast path;
- تطبيق خارجي frame carries the cache across per-frame
  canvases and does not redraw on non-visual MOVE.
"""
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


for rel in ("android/yev_android_bridge.c",
            "apps/external/android/yev_android_bridge.c"):
    src = (ROOT / rel).read_text()
    check(rel + " letterbox re-dirty only on pending resize",
          "if (atomic_load(&g.pending_size) != 0)" in src)
    check(rel + " bar-only letterbox fill",
          "buffer_fill_rect(&buffer, 0, 0, buffer.width, dy,"
          in src)
    check(rel + " blit fast paths",
          "static void blit_frame(" in src
          and "dw == fw && dh == fh" in src
          and "dw % fw == 0" in src
          and "col_sx" in src)
    # closure46 deadlock fix must not regress
    check(rel + " probe after unlock (closure46)",
          "int do_probe = 0;" in src)

gfx = (ROOT / "std/gfx.yev").read_text()
check("gfx label cache", "struct GfxTextCache" in gfx
      and "gfx_text_cache_blit" in gfx
      and "GFX_TEXT_CACHE_MAX" in gfx)
check("gfx canvas ensure_size + cache take/set",
      "fn gfx_canvas_ensure_size" in gfx
      and "fn gfx_canvas_take_text_cache" in gfx
      and "fn gfx_canvas_set_text_cache" in gfx)
check("gfx canvas pre-sized via resize",
      "pixels.resize(w * h, bg & 16777215)" in gfx)
check("font meta binary dispatch",
      "Binary dispatch over the same table" in gfx)

for rel in ("src/checker.rs", "src/yir.rs",
            "runtime/yev_rt.s", "runtime/yev_rt_syscall.s",
            "runtime/yev_rt_aarch64.s"):
    check(rel + " List.resize",
          "yev_rt_list_resize" in (ROOT / rel).read_text()
          or '"resize"' in (ROOT / rel).read_text())

mui = (ROOT / "std/mobile_ui.yev").read_text()
check("mui_render_over + touch_move_visual + index fast path",
      "fn mui_render_over" in mui
      and "fn mui_touch_move_visual" in mui
      and "app.nodes[id - 1].id == id" in mui)

app = (ROOT / "apps/external/src/main.yev").read_text()
check("external-app cache carried across frames",
      "frame_caches: List<GfxTextCache>" in app
      and "gfx_canvas_take_text_cache" in app)
check("external-app MOVE redraw only when visual",
      "mui_touch_move_visual" in app
      and "action != YEV_TOUCH_MOVE" in app)

apk = ROOT / "apps/external/build/android/external-app.apk"
if apk.exists():
    z = zipfile.ZipFile(apk)
    libs = [n for n in z.namelist() if n.endswith("libyev.so")]
    check("APK has libyev.so", bool(libs))
    if libs:
        so = z.read(libs[0])
        check("APK libyev.so has list_resize runtime",
              b"yev_rt_list_resize" in so
              or b"list_resize" in so)
else:
    check("APK exists", False)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
