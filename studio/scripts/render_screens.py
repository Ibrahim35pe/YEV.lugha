#!/usr/bin/env python3
"""Render every screen of a studio app to PPM/PNG on host.

Usage:
  python3 studio/scripts/render_screens.py \
      studio/demo-app/main.yev "نبض" /tmp/nabdh-screens \
      [--width 720] [--height 1600]

Uses the exact generated entry build_apk.py packages
(collector + std/studio_ui.yev renderer), so the images
are what the phone frame contains, at the requested
frame size. Writes <out>-<screen>.ppm and, when Pillow
is available, PNGs plus a contact sheet <out>-all.png.
"""
import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_apk

HARNESS = r'''
fn render_main() -> Int {
    var app = yev_android_create(&"", 411, 914, 2625, 1, 1);
    var screen = 0;
    while screen < app.collected.screens {
        app.screen = screen;
        app.dirty = true;
        let pixels = yev_android_frame(&mut app,
                                       __W__, __H__);
        var canvas = GfxCanvas {
            w: __W__, h: __H__, pixels: pixels,
            text_cache: [gfx_text_cache_new()]
        };
        let path = "__OUT__-" + to_string(screen) + ".ppm";
        if !gfx_save_ppm(&canvas, &path) {
            println("save failed " + path);
            return 1;
        }
        println("screen " + to_string(screen) + " "
            + app.collected.screen_names[screen]);
        screen = screen + 1;
    }
    return 0;
}
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("app_name")
    parser.add_argument("out_prefix")
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=1600)
    args = parser.parse_args()

    source = os.path.abspath(args.source)
    with open(source, encoding="utf-8") as f:
        src = f.read()
    out_dir = os.path.dirname(os.path.abspath(args.out_prefix))
    os.makedirs(out_dir, exist_ok=True)
    generated, shape = build_apk.generate_entry(
        src, args.app_name, os.path.dirname(source), out_dir)
    if shape != "studio-ui":
        print("only studio-ui apps can be rendered",
              file=sys.stderr)
        return 2
    # Computed preview values, like build_apk.
    yevc = build_apk.find_yevc()
    out = subprocess.run([yevc, "run", source],
                         capture_output=True, text=True)
    import re
    for key, value in re.findall(
            r"^preview:([A-Za-z0-9_]+)=(.*)$", out.stdout,
            re.M):
        generated = generated.replace("{" + key + "}",
                                      value.strip())
    generated = generated.replace("fn main() -> Int {",
                                  "fn host_selftest() -> Int {",
                                  1)
    harness = (HARNESS.replace("__W__", str(args.width))
               .replace("__H__", str(args.height))
               .replace("__OUT__",
                        os.path.abspath(args.out_prefix)))
    generated += harness
    generated += "\nfn main() -> Int { return render_main(); }\n"
    entry = os.path.abspath(args.out_prefix) + "-entry.yev"
    with open(entry, "w", encoding="utf-8") as f:
        f.write(generated)
    binary = os.path.abspath(args.out_prefix) + "-render"
    subprocess.run([yevc, "build", entry, "-o", binary,
                    "--opt"], check=True)
    subprocess.run([binary], check=True)
    try:
        from PIL import Image
    except ImportError:
        print("Pillow missing; PPMs only")
        return 0
    images = []
    screen = 0
    while True:
        ppm = f"{args.out_prefix}-{screen}.ppm"
        if not os.path.isfile(ppm):
            break
        im = Image.open(ppm)
        im.save(f"{args.out_prefix}-{screen}.png")
        images.append(im)
        screen += 1
    if images:
        thumb_w = 360
        thumbs = [im.resize(
            (thumb_w,
             int(im.height * thumb_w / im.width)))
            for im in images]
        sheet = Image.new(
            "RGB", (thumb_w * len(thumbs),
                    max(t.height for t in thumbs)))
        x = 0
        for t in thumbs:
            sheet.paste(t, (x, 0))
            x += thumb_w
        sheet.save(f"{args.out_prefix}-all.png")
        print(f"wrote {len(images)} screens + contact sheet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
