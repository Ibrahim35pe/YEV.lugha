#!/usr/bin/env python3
"""Generate the README artwork in docs/assets/.

Logo, architecture map, feature grid and standard-library map are
drawn programmatically (Pillow). The terminal images and the gfx
demo are real output: this script builds and runs the examples with
yevc and renders exactly what they printed / drew.

Usage:
    cargo build            # provides target/debug/yevc
    python3 scripts/make_readme_assets.py

Requires Pillow with libraqm (Arabic shaping) and the Noto fonts.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"
FONTS = Path("/usr/share/fonts/truetype")

NAVY = (11, 16, 38)
NAVY2 = (20, 27, 58)
PANEL = (17, 23, 48)
PANEL2 = (22, 30, 62)
LINE = (52, 64, 110)
TEAL = (0, 194, 168)
BLUE = (72, 120, 246)
VIOLET = (139, 92, 246)
TEXT = (230, 234, 246)
MUTED = (154, 166, 199)
FAINT = (110, 122, 160)


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def sans(size, bold=False):
    return font("noto/NotoSans-Bold.ttf" if bold else "noto/NotoSans-Regular.ttf", size)


def kufi(size):
    return font("noto/NotoKufiArabic-Bold.ttf", size)


def arabic(size, bold=False):
    return font(
        "noto/NotoSansArabic-Bold.ttf" if bold else "noto/NotoSansArabic-Regular.ttf",
        size,
    )


def mono(size, bold=False):
    return font(
        "noto/NotoSansMono-Bold.ttf" if bold else "noto/NotoSansMono-Regular.ttf", size
    )


def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def gradient(size, stops, diagonal=True):
    """stops: [(pos0..1, rgb), ...] — built small, then resized."""
    w, h = size
    sw, sh = min(w, 320), min(h, 320)
    img = Image.new("RGB", (sw, sh))
    px = img.load()
    for y in range(sh):
        for x in range(sw):
            t = (x / max(sw - 1, 1) * 0.75 + y / max(sh - 1, 1) * 0.25) if diagonal else y / max(sh - 1, 1)
            for i in range(len(stops) - 1):
                p0, c0 = stops[i]
                p1, c1 = stops[i + 1]
                if p0 <= t <= p1:
                    px[x, y] = lerp(c0, c1, (t - p0) / max(p1 - p0, 1e-9))
                    break
            else:
                px[x, y] = stops[-1][1]
    return img.resize(size, Image.BILINEAR)


def rounded_mask(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius, fill=255)
    return mask


def panel(img, box, radius=28, fill=PANEL, outline=LINE, width=2):
    ImageDraw.Draw(img).rounded_rectangle(box, radius, fill=fill, outline=outline, width=width)


def text_w(draw, s, f, rtl=False):
    kw = {"direction": "rtl", "language": "ar"} if rtl else {}
    box = draw.textbbox((0, 0), s, font=f, **kw)
    return box[2] - box[0]


def draw_ar(draw, xy, s, f, fill, anchor="la"):
    draw.text(xy, s, font=f, fill=fill, anchor=anchor, direction="rtl", language="ar")


def draw_ar_center(draw, cx, y, s, f, fill):
    w = text_w(draw, s, f, rtl=True)
    draw_ar(draw, (cx + w / 2, y), s, f, fill, anchor="ra")


def draw_center(draw, cx, y, s, f, fill, spacing=0):
    if spacing:
        total = sum(text_w(draw, ch, f) + spacing for ch in s) - spacing
        x = cx - total / 2
        for ch in s:
            draw.text((x, y), ch, font=f, fill=fill, anchor="la")
            x += text_w(draw, ch, f) + spacing
    else:
        draw.text((cx, y), s, font=f, fill=fill, anchor="ma")


def draw_mark(size):
    """The Y mark: two branches converging into one stem, gradient-filled."""
    ss = 4  # supersample
    s = size * ss
    mask = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(mask)
    left = (0.24 * s, 0.20 * s)
    right = (0.76 * s, 0.20 * s)
    joint = (0.50 * s, 0.54 * s)
    bottom = (0.50 * s, 0.86 * s)
    width = int(0.165 * s)
    for a, b in ((left, joint), (right, joint), (joint, bottom)):
        d.line([a, b], fill=255, width=width)
    r = width / 2
    for cx, cy in (left, right, bottom):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    grad = gradient((s, s), [(0.0, TEAL), (0.45, (0, 170, 200)), (0.75, BLUE), (1.0, VIOLET)])
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    return out.resize((size, size), Image.LANCZOS)


def draw_tile(size):
    """Mark on a dark rounded tile with a gradient edge."""
    ss = 2
    s = size * ss
    tile = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bg = gradient((s, s), [(0.0, NAVY2), (1.0, (30, 20, 66))])
    tile.paste(bg, (0, 0), rounded_mask((s, s), int(0.22 * s)))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle(
        [2, 2, s - 3, s - 3], int(0.22 * s), outline=(70, 84, 140, 255), width=3
    )
    mark = draw_mark(int(s * 0.78))
    tile.alpha_composite(mark, (int(s * 0.11), int(s * 0.11)))
    return tile.resize((size, size), Image.LANCZOS)


def make_logo():
    w, h = 1800, 560
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bg = gradient((w, h), [(0.0, (13, 19, 46)), (0.6, NAVY), (1.0, (34, 20, 70))])
    img.paste(bg, (0, 0), rounded_mask((w, h), 64))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, w - 3, h - 3], 64, outline=(70, 84, 140, 255), width=3)
    # faint branch lines in the background, right side
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for i, alpha in enumerate((34, 24, 16)):
        y0 = 90 + i * 46
        od.line([(w - 520, y0), (w - 250, h // 2), (w - 250, h - 70)],
                fill=(139, 92, 246, alpha), width=10)
    img.alpha_composite(overlay)
    img.alpha_composite(draw_tile(360), (110, 100))
    d = ImageDraw.Draw(img)
    x = 580
    # wordmark, letterspaced
    word, f = "YEV", sans(196, bold=True)
    spacing = 26
    cx = x
    for ch in word:
        d.text((cx, 88), ch, font=f, fill=TEXT, anchor="la")
        cx += text_w(d, ch, f) + spacing
    # gradient rule under the wordmark
    rule = gradient((cx - x - spacing, 10), [(0.0, TEAL), (0.55, BLUE), (1.0, VIOLET)])
    img.paste(rule, (x + 6, 318))
    d = ImageDraw.Draw(img)
    draw_ar(d, (x + 640, 348), "لغة برمجة مستقلة", kufi(66), TEAL, anchor="ra")
    draw_center(d, x + 320, 452, "AN INDEPENDENT PROGRAMMING LANGUAGE",
                sans(33, bold=True), MUTED, spacing=6)
    img.save(ASSETS / "yev-logo.png", optimize=True)
    draw_tile(1024).save(ASSETS / "yev-mark.png", optimize=True)


def header(d, w, ar_title, en_title, ar_sub):
    draw_ar_center(d, w // 2, 44, ar_title, kufi(58), TEXT)
    draw_center(d, w // 2, 128, en_title, sans(30, bold=True), TEAL, spacing=5)
    draw_ar_center(d, w // 2, 172, ar_sub, arabic(32), MUTED)


def canvas(w, h):
    img = gradient((w, h), [(0.0, (13, 19, 46)), (0.55, NAVY), (1.0, (28, 18, 60))])
    return img.convert("RGBA")


def make_architecture():
    w, h = 1800, 1180
    img = canvas(w, h)
    d = ImageDraw.Draw(img)
    header(d, w, "خريطة اللغة", "THE YEV MAP",
           "من المصدر إلى ملف تنفيذي أصلي، بمترجمها ومجمّعها ورابطها")
    # pipeline row
    stages = [
        (".yev", "المصدر", "source"),
        ("Lexer · Parser", "التحليل", "grammar"),
        ("Checker", "الأنواع والملكية", "types · ownership"),
        ("YIR", "التمثيل الوسيط", "+ optimizer"),
        ("Codegen", "توليد الكود", "x86-64 · AArch64"),
        ("Assembler · Linker", "المجمّع والرابط", "own ELF linker"),
    ]
    x0, y0, bw, bh, gap = 60, 250, 252, 150, 30
    for i, (en, ar, sub) in enumerate(stages):
        x = x0 + i * (bw + gap)
        panel(img, [x, y0, x + bw, y0 + bh], 24,
              fill=PANEL2 if i in (2, 3) else PANEL)
        d = ImageDraw.Draw(img)
        draw_center(d, x + bw // 2, y0 + 22, en, mono(23, bold=True), TEXT)
        draw_ar_center(d, x + bw // 2, y0 + 66, ar, arabic(30, bold=True), TEAL)
        draw_center(d, x + bw // 2, y0 + 112, sub, sans(23), MUTED)
        if i < len(stages) - 1:
            ax = x + bw + 4
            d.line([(ax, y0 + bh // 2), (ax + gap - 8, y0 + bh // 2)],
                   fill=VIOLET, width=5)
            d.polygon([(ax + gap - 8, y0 + bh // 2 - 9),
                       (ax + gap - 8, y0 + bh // 2 + 9),
                       (ax + gap + 2, y0 + bh // 2)], fill=VIOLET)
    # outputs strip
    oy = 440
    panel(img, [60, oy, w - 60, oy + 118], 24, fill=(14, 34, 44), outline=(30, 90, 84))
    d = ImageDraw.Draw(img)
    draw_center(d, w // 2, oy + 18,
                "static native binary  ·  no libc  ·  Android APK / AAB  ·  AArch64",
                mono(30, bold=True), TEXT)
    draw_ar_center(d, w // 2, oy + 60, "ملف تنفيذي ثابت أصلي، بلا مكتبات لغة أخرى في مسار البناء",
                   arabic(28), MUTED)
    # three columns
    cols = [
        ("المكتبة القياسية", "91 std units — written in YEV",
         ["collections · math · time · localization",
          "tls · quic · http2 · dns · regex",
          "sqlite · json · csv · yaml · toml",
          "crypto · x509 · websocket · mqtt",
          "gfx · graphics3d · media · jpeg"]),
        ("المحركات", "application engines",
         ["mobile · mobile_ui · navigation · state",
          "camera · location · sensors · maps",
          "biometric · bluetooth_nfc · haptics",
          "game · animation · audio · video",
          "ai · ml · vision · accessibility"]),
        ("الأدوات", "toolchain",
         ["yevc — build · run · test · fmt · lint",
          "YEV Studio — Arabic RTL IDE",
          "LSP — hover · rename · completion",
          "registry — TLS + Ed25519 signing",
          "debugger · profiler · package manager"]),
    ]
    cw, cy, ch = 540, 598, 336
    for i, (ar, en, lines) in enumerate(cols):
        x = 60 + i * (cw + 30)
        panel(img, [x, cy, x + cw, cy + ch], 24)
        d = ImageDraw.Draw(img)
        draw_ar_center(d, x + cw // 2, cy + 24, ar, kufi(40), TEXT)
        draw_center(d, x + cw // 2, cy + 92, en, sans(24, bold=True), TEAL)
        for j, line in enumerate(lines):
            draw_center(d, x + cw // 2, cy + 148 + j * 38, line, mono(21), MUTED)
    # bottom strip: self-hosting + Arabic
    by = 958
    panel(img, [60, by, w - 60, by + 160], 24, fill=(26, 18, 56), outline=(84, 62, 140))
    d = ImageDraw.Draw(img)
    draw_center(d, w // 2, by + 22,
                "self-host compiler written in YEV — byte-identical fixed point",
                mono(29, bold=True), TEXT)
    draw_ar_center(d, w // 2, by + 72,
                   "مترجم مكتوب باللغة نفسها يترجم مصدره بنقطة ثبات حرفية، عربي كامل الاتجاه، 105 لغة، 498 منطقة زمنية",
                   arabic(31, bold=True), (196, 181, 253))
    img.convert("RGB").save(ASSETS / "architecture.png", optimize=True)


def make_features():
    w, h = 1800, 1080
    img = canvas(w, h)
    d = ImageDraw.Draw(img)
    header(d, w, "اللغة في لمحة", "THE LANGUAGE AT A GLANCE",
           "أمان الذاكرة بلا جامع قمامة إلزامي، وأنواع صارمة بلا قيم فارغة افتراضية")
    tiles = [
        ("&mut", "الملكية والاستعارة", "Ownership & borrowing",
         "ذاكرة آمنة تُفحص وقت الترجمة"),
        ("match", "مطابقة الأنماط", "Pattern matching · no null",
         "الغياب والخطأ قيم صريحة في الأنواع"),
        ("<T>", "العموميات والإغلاقات", "Generics & closures",
         "دوال وبنى وتعدادات عامة بواجهات"),
        ("async", "غير المتزامن والقنوات", "Async · channels · select",
         "مهام وقنوات محدودة وضغط خلفي"),
        ("actor", "الممثلون والإشراف", "Actors & supervision",
         "صناديق بريد مكتوبة الأنواع"),
        ("requires", "العقود والمولّدات", "Contracts & generators",
         "شروط قبلية وبعدية ومولّدات كسولة"),
        ("@derive", "الماكرو والانعكاس", "Macros · derive · reflection",
         "توليد كود وفحص بنية مبكر"),
        ("extends", "الوراثة", "Inheritance",
         "فئات مجردة ونهائية وإرسال ديناميكي"),
    ]
    cw, ch, x0, y0, gx, gy = 405, 330, 60, 250, 20, 24
    for i, (tag, ar, en, desc) in enumerate(tiles):
        x = x0 + (i % 4) * (cw + gx)
        y = y0 + (i // 4) * (ch + gy)
        panel(img, [x, y, x + cw, y + ch], 26)
        d = ImageDraw.Draw(img)
        accent = lerp(TEAL, VIOLET, (i % 4) / 3)
        d.rounded_rectangle([x, y, x + cw, y + 10], 5, fill=accent)
        draw_center(d, x + cw // 2, y + 44, tag, mono(52, bold=True), accent)
        draw_ar_center(d, x + cw // 2, y + 128, ar, arabic(36, bold=True), TEXT)
        draw_center(d, x + cw // 2, y + 196, en, sans(25, bold=True), TEAL)
        draw_ar_center(d, x + cw // 2, y + 244, desc, arabic(27), MUTED)
    img.convert("RGB").save(ASSETS / "features.png", optimize=True)


STD_GROUPS = [
    ("الأساس والبيانات", "core & data", [
        "core", "collections", "math", "decimal", "random", "sort",
        "hash", "encoding", "text", "time", "datetime", "tzdata",
        "localization", "locdata", "data", "json", "csv", "xml",
        "yaml", "toml", "ini", "kv", "db", "sqlite_write", "zip",
        "diff", "glob", "url", "regex", "template", "markdown",
        "validation", "resource",
    ]),
    ("الشبكات والأمان", "network & security", [
        "net", "http", "https", "http2", "websocket", "dns", "tls",
        "x509", "crypto", "quic", "mqtt", "mqtt5", "mqtt_broker",
        "smtp", "server", "cloud", "secure_storage",
    ]),
    ("التزامن والأدوات", "concurrency & tooling", [
        "concurrent", "supervision", "contracts", "proptest",
        "testkit", "debugger", "observability", "plugin",
        "hot_reload", "state", "navigation",
    ]),
    ("الوسائط والرسوميات", "media & graphics", [
        "gfx", "graphics3d", "gpu", "ui", "mobile_ui", "animation",
        "audio", "media", "video", "vision", "photo", "game", "geo",
        "maps",
    ]),
    ("الهاتف والجهاز", "mobile & device", [
        "mobile", "device", "device_adapters", "hardware_sessions",
        "camera", "location", "sensors", "bluetooth_nfc", "biometric",
        "contacts_calendar", "files_share", "haptics", "media_session",
        "accessibility",
    ]),
    ("الذكاء", "intelligence", ["ai", "ml"]),
]


def make_std_map():
    units = sorted(p.stem for p in (ROOT / "std").glob("*.yev"))
    grouped = sorted(u for _, _, us in STD_GROUPS for u in us)
    assert grouped == units, f"std groups out of date: {set(units) ^ set(grouped)}"
    w, h = 1800, 1560
    img = canvas(w, h)
    d = ImageDraw.Draw(img)
    header(d, w, "المكتبة القياسية", f"{len(units)} UNITS — WRITTEN IN YEV ITSELF",
           "كل وحدة مكتوبة باللغة نفسها، من الشبكات الآمنة إلى الكاميرا والخرائط")
    # two columns of group panels, heights by chip rows
    col_x = [60, 920]
    col_y = [250, 250]
    cw = 820
    chip_f = mono(24)
    for gi, (ar, en, us) in enumerate(STD_GROUPS):
        col = 0 if col_y[0] <= col_y[1] else 1
        x, y = col_x[col], col_y[col]
        # wrap chips
        rows, row, rx = [], [], 0
        for u in us:
            tw = text_w(d, u, chip_f) + 36
            if rx + tw > cw - 48 and row:
                rows.append(row)
                row, rx = [], 0
            row.append((u, tw))
            rx += tw + 12
        if row:
            rows.append(row)
        ph = 108 + len(rows) * 56 + 18
        panel(img, [x, y, x + cw, y + ph], 24)
        d = ImageDraw.Draw(img)
        accent = lerp(TEAL, VIOLET, gi / max(len(STD_GROUPS) - 1, 1))
        draw_ar(d, (x + cw - 28, y + 20), ar, arabic(34, bold=True), TEXT, anchor="ra")
        d.text((x + 28, y + 30), en.upper(), font=sans(23, bold=True),
               fill=accent, anchor="la")
        cy = y + 96
        for row in rows:
            cx = x + 24
            for u, tw in row:
                d.rounded_rectangle([cx, cy, cx + tw, cy + 44], 12,
                                    fill=PANEL2, outline=LINE, width=1)
                draw_center(d, cx + tw // 2, cy + 7, u, chip_f, (196, 206, 232))
                cx += tw + 12
            cy += 56
        col_y[col] = y + ph + 24
    img = img.crop((0, 0, w, max(col_y) + 36))
    img.convert("RGB").save(ASSETS / "std-map.png", optimize=True)


def has_arabic(s):
    return any("\u0600" <= ch <= "\u06ff" for ch in s)


def make_terminal(name, title, lines):
    """lines: list of str; '$ ' prefix = prompt. Rendered verbatim."""
    w = 1600
    longest = max((len(ln) for ln in lines), default=40)
    fs = max(20, min(27, int((w - 90) / (longest * 0.6))))
    lh = fs + 15
    h = 84 + lh * len(lines) + 30
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bg = gradient((w, h), [(0.0, (16, 21, 44)), (1.0, (10, 13, 32))], diagonal=False)
    img.paste(bg, (0, 0), rounded_mask((w, h), 28))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, w - 3, h - 3], 28, outline=(70, 84, 140, 255), width=2)
    for i, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        cx = 44 + i * 36
        d.ellipse([cx - 11, 30, cx + 11, 52], fill=c)
    draw_center(d, w // 2, 22, title, mono(25, bold=True), MUTED)
    d.line([(0, 72), (w, 72)], fill=LINE, width=2)
    y = 92
    for line in lines:
        if line.startswith("$ "):
            d.text((40, y), "$", font=mono(fs, bold=True), fill=TEAL, anchor="la")
            rest = line[2:]
            if "  # " in rest:
                cmd, comment = rest.split("  # ", 1)
                d.text((76, y), cmd, font=mono(fs), fill=TEXT, anchor="la")
                cx = 76 + text_w(d, cmd + "  ", mono(fs))
                d.text((cx, y), "# " + comment, font=mono(fs), fill=FAINT, anchor="la")
            else:
                d.text((76, y), rest, font=mono(fs), fill=TEXT, anchor="la")
        elif line == "…":
            d.text((40, y), "…", font=mono(fs), fill=FAINT, anchor="la")
        elif has_arabic(line):
            draw_ar(d, (40 + text_w(d, line, arabic(30), rtl=True), y - 4),
                    line, arabic(30), (167, 243, 208), anchor="ra")
        elif line.startswith("built:"):
            d.text((40, y), line, font=mono(fs), fill=(167, 243, 208), anchor="la")
        else:
            d.text((40, y), line, font=mono(fs), fill=(203, 213, 240), anchor="la")
        y += lh
    img.save(ASSETS / name, optimize=True)


def run(cmd, cwd=ROOT):
    out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=300)
    return (out.stdout + out.stderr).strip("\n")


def make_captures(yevc):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        lines = ["$ yevc build examples/hello.yev -o hello"]
        lines.append(run([yevc, "build", "examples/hello.yev", "-o", str(td / "hello")])
                     .replace(str(td / "hello"), "hello"))
        lines += ["$ ./hello", run([str(td / "hello")]), "$ file hello"]
        lines.append(run(["file", str(td / "hello")]).replace(str(td / "hello"), "hello"))
        lines.append("$ ls -la hello")
        ls = run(["ls", "-la", str(td / "hello")]).split()
        lines.append(f"{ls[0]} {ls[4]} hello")
        make_terminal("terminal-hello.png", "yevc — build & run", lines)

        lines = ["$ yevc build examples/collections_catalog.yev -o cc && ./cc"]
        lines.append(run([yevc, "build", "examples/collections_catalog.yev",
                          "-o", str(td / "cc")]).replace(str(td / "cc"), "cc"))
        lines += run([str(td / "cc")]).splitlines()
        lines += ["", "$ yevc build examples/localization_time.yev -o lt && ./lt"]
        run([yevc, "build", "examples/localization_time.yev", "-o", str(td / "lt")])
        lines += run([str(td / "lt")]).splitlines()
        make_terminal("terminal-collections.png",
                      "collections · localization · time", lines)

        help_lines = run([yevc, "--help"]).splitlines()
        keep = [ln for ln in help_lines if any(
            ln.strip().startswith(f"yevc {c} ") or ln.strip() == f"yevc {c}"
            for c in ("check", "build", "run", "new", "test", "fmt", "lint",
                      "doc", "add", "publish", "registry", "keygen", "verify",
                      "debug", "bench", "mobile", "lsp", "emit-yir", "disasm"))]
        make_terminal("terminal-yevc.png", "yevc --help (excerpt)",
                      ["$ yevc --help", help_lines[0], "usage:"] + keep + ["…"])

        run([yevc, "build", "examples/gfx_demo.yev", "-o", str(td / "gfx_demo")])
        run([str(td / "gfx_demo")], cwd=td)
        Image.open(td / "yev-gfx-demo.ppm").save(
            ASSETS / "gfx-demo.png", optimize=True)


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    yevc = ROOT / "target" / "debug" / "yevc"
    if not yevc.exists():
        yevc = Path(os.environ.get("YEVC", "yevc"))
    make_logo()
    make_architecture()
    make_features()
    make_std_map()
    make_captures(str(yevc))
    for p in sorted(ASSETS.glob("*.png")):
        with Image.open(p) as im:
            print(f"{p.relative_to(ROOT)}  {im.size[0]}x{im.size[1]}  "
                  f"{p.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    sys.exit(main())
