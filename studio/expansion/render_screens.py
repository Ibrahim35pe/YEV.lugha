#!/usr/bin/env python3
"""Render every screen of a Studio app to PNGs.

Uses build_apk.generate_entry (the exact generated entry
the APK ships), swaps its host main for a renderer that
frames each screen at 540x960 and writes PPMs, runs it
with yevc, then converts to PNG + a contact sheet with
Pillow. Preview values are substituted from a real run
of the app first, exactly like the APK build.

Usage:
  python3 studio/expansion/render_screens.py \
      studio/apps/external/main.yev "تطبيق خارجي" external-app \
      [--accent #FF5E3A --accent2 #DB2777 --icon-style sun]
Output: ~/workspace/yev-studio-apk/screens-expansion/
        <slug>-<n>.png and <slug>-all.png
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "studio", "scripts"))
import build_apk  # noqa: E402

RENDER_MAIN = r'''
fn render_write_ppm(path: &String, pixels: &List<Int>,
                    w: Int, h: Int) -> Bool {
    var pieces: List<String> = [];
    pieces.push("P6\n" + to_string(w) + " "
        + to_string(h) + "\n255\n");
    var i = 0;
    while i < pixels.len() {
        let c = pixels[i];
        pieces.push(byte_string((c / 65536) % 256));
        pieces.push(byte_string((c / 256) % 256));
        pieces.push(byte_string(c % 256));
        i = i + 1;
    }
    return write_file(path, &gfx_join_pieces(pieces));
}
fn main() -> Int {
    var app = yev_android_create(&"", 360, 640, 1500,
                                 1, 1);
    __IDENTITY__
    var s = 0;
    while s < app.collected.screens {
        app.screen = s;
        app.dirty = true;
        let frame = yev_android_frame(&mut app, 540, 960);
        let path = "__OUT__-" + to_string(s) + ".ppm";
        let ok = render_write_ppm(&path, &frame, 540, 960);
        println("screen " + to_string(s) + " "
            + app.collected.screen_names[s]
            + " saved=" + to_string(ok));
        s = s + 1;
    }
    return 0;
}
'''


def hex_int(value):
    return int(value.lstrip("#"), 16) if value else 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("app_name")
    parser.add_argument("slug")
    parser.add_argument("--accent", default="")
    parser.add_argument("--accent2", default="")
    parser.add_argument("--icon-style", default="")
    parser.add_argument(
        "--out-dir",
        default=os.path.expanduser(
            "~/workspace/yev-studio-apk/screens-expansion"))
    args = parser.parse_args()

    source = os.path.abspath(args.source)
    yevc = os.path.join(REPO, "target", "debug", "yevc")
    os.makedirs(args.out_dir, exist_ok=True)
    out_prefix = os.path.join(args.out_dir, args.slug)

    with open(source, encoding="utf-8") as fh:
        src = fh.read()
    with tempfile.TemporaryDirectory() as td:
        styles = {"pulse": 0, "awning": 1, "star": 2,
                  "leaf": 3, "wave": 4, "sun": 5,
                  "coin": 6, "book": 7, "heart": 8}
        identity = (hex_int(args.accent),
                    hex_int(args.accent2),
                    styles.get(args.icon_style, -1))
        generated, shape = build_apk.generate_entry(
            src, args.app_name, os.path.dirname(source), td,
            identity=identity)
        assert shape == "studio-ui", shape
        # Real preview values from running the app itself.
        out = subprocess.run(
            [yevc, "run", source], capture_output=True,
            text=True, timeout=300)
        print(out.stdout)
        if out.returncode != 0:
            print(out.stderr, file=sys.stderr)
            return out.returncode
        values = dict(re.findall(
            r"^preview:([A-Za-z0-9_]+)=(.*)$", out.stdout,
            re.M))
        for key, value in values.items():
            generated = generated.replace(
                "{" + key + "}", value.strip())
        # Swap generated host main for the renderer.
        generated = re.sub(
            r"^fn main\(\) -> Int \{.*?^\}\n",
            "", generated, count=1, flags=re.M | re.S)
        render = RENDER_MAIN.replace(
            "__IDENTITY__", "").replace(
            "__OUT__", out_prefix)
        entry = os.path.join(td, "render.yev")
        with open(entry, "w", encoding="utf-8") as fh:
            fh.write(generated + "\n" + render)
        out = subprocess.run(
            [yevc, "run", entry], capture_output=True,
            text=True, timeout=300)
        print(out.stdout)
        if out.returncode != 0:
            print(out.stderr, file=sys.stderr)
            return out.returncode

    from PIL import Image
    pngs = []
    n = 0
    while os.path.isfile(f"{out_prefix}-{n}.ppm"):
        im = Image.open(f"{out_prefix}-{n}.ppm")
        png = f"{out_prefix}-{n}.png"
        im.save(png)
        pngs.append(png)
        n += 1
    if pngs:
        imgs = [Image.open(p) for p in pngs]
        w, h = imgs[0].size
        sheet = Image.new(
            "RGB", (w * len(imgs), h), (10, 10, 20))
        for i, im in enumerate(imgs):
            sheet.paste(im, (i * w, 0))
        sheet_path = f"{out_prefix}-all.png"
        sheet.save(sheet_path)
        print("sheet:", sheet_path, sheet.size)
    print("screens:", len(pngs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
