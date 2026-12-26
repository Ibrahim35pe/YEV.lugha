#!/usr/bin/env python3
"""Wave-5 engines completion check (animation/accessibility/
localization).

1. Builds and runs tests/wave5_engines/engines5_test.yev
   (per-unit check counts, REF values).
2. Verifies REF values against independent references:
   Penner/CSS easing formulas, OKLab and WCAG contrast math in
   Python, and Unicode CLDR via Node's Intl (ICU) for plural
   categories, number/percent/currency/compact formatting.
3. Builds and runs the outside-developer example
   examples/animation_accessibility_localization.yev.
4. All-std coexistence probe (every std module in one program).
"""
import datetime
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


YEVC = ROOT / "target" / "debug" / "yevc"
COUNTS = [0, 1, 2, 3, 5, 6, 7, 10, 11, 14, 19, 21, 22, 25,
          100, 101, 102, 103, 111, 1000000]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout


def close(name, got, want, tol):
    if abs(got - want) > tol:
        print(f"REF MISMATCH {name}: yev={got} reference={want} "
              f"tol={tol}")
        sys.exit(1)
    print(f"ref {name}: OK ({got} vs {want})")


def exact(name, got, want):
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} "
              f"reference={want!r}")
        sys.exit(1)
    print(f"ref {name}: OK ({got!r})")


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


# ---------- independent animation references ----------

def penner(name, t):
    if name == "in-quart":
        return t ** 4
    if name == "out-quart":
        return 1 - (1 - t) ** 4
    if name == "inout-quart":
        return 8 * t ** 4 if t < 0.5 else 1 - (-2 * t + 2) ** 4 / 2
    if name == "in-quint":
        return t ** 5
    if name == "out-quint":
        return 1 - (1 - t) ** 5
    if name == "inout-quint":
        return 16 * t ** 5 if t < 0.5 else 1 - (-2 * t + 2) ** 5 / 2
    if name == "in-elastic":
        c4 = 2 * math.pi / 3
        return -(2 ** (10 * t - 10)) * math.sin((t * 10 - 10.75) * c4)
    if name == "inout-elastic":
        c5 = 2 * math.pi / 4.5
        if t < 0.5:
            return -(2 ** (20 * t - 10)) * math.sin(
                (20 * t - 11.125) * c5) / 2
        return (2 ** (-20 * t + 10)) * math.sin(
            (20 * t - 11.125) * c5) / 2 + 1
    raise KeyError(name)


def srgb_to_linear(byte):
    c = byte / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def oklab(color):
    r = srgb_to_linear((color >> 16) & 255)
    g = srgb_to_linear((color >> 8) & 255)
    b = srgb_to_linear(color & 255)
    l = (0.4122214708 * r + 0.5363325363 * g
         + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g
         + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g
         + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def oklab_to_srgb(lab):
    big_l, big_a, big_b = lab
    l_ = big_l + 0.3963377774 * big_a + 0.2158037573 * big_b
    m_ = big_l - 0.1055613458 * big_a - 0.0638541728 * big_b
    s_ = big_l - 0.0894841775 * big_a - 1.2914855480 * big_b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    rgb = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    out = []
    for c in rgb:
        c = min(1.0, max(0.0, c))
        v = c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        out.append(round(v * 255))
    return (out[0] << 16) | (out[1] << 8) | out[2]


# ---------- independent accessibility references ----------

def luminance(color):
    r = srgb_to_linear((color >> 16) & 255)
    g = srgb_to_linear((color >> 8) & 255)
    b = srgb_to_linear(color & 255)
    # WCAG threshold is 0.03928; srgb_to_linear uses 0.04045.
    # No channel in the test palette falls between them.
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_milli(fg, bg):
    l1, l2 = sorted((luminance(fg), luminance(bg)), reverse=True)
    return round((l1 + 0.05) / (l2 + 0.05) * 1000)


def blend(color, toward, step):
    def ch(c, t):
        return (c * (256 - step) + t * step + 128) // 256
    return ((ch((color >> 16) & 255, (toward >> 16) & 255) << 16)
            | (ch((color >> 8) & 255, (toward >> 8) & 255) << 8)
            | ch(color & 255, toward & 255))


def suggest_fg(fg, bg, target):
    if contrast_milli(fg, bg) >= target:
        return fg
    best = None
    for toward in (0, 0xFFFFFF):
        for step in range(257):
            if contrast_milli(blend(fg, toward, step), bg) >= target:
                if best is None or step < best[0]:
                    best = (step, blend(fg, toward, step))
                break
    return best[1] if best else fg


# ---------- Node Intl (CLDR) reference ----------

NODE_SCRIPT = r"""
const counts = JSON.parse(process.argv[1]);
const langs = JSON.parse(process.argv[2]);
const locales = JSON.parse(process.argv[3]);
const out = {plural: {}, numfmt: {}, pctfmt: {}, currency: {},
             compact: {}};
for (const lang of langs) {
  const pr = new Intl.PluralRules(lang);
  out.plural[lang] = counts.map(n => pr.select(n)).join(",");
}
for (const loc of locales) {
  out.numfmt[loc] = new Intl.NumberFormat(loc, {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  }).format(1234567.89);
  out.pctfmt[loc] = new Intl.NumberFormat(loc, {
    style: "percent", minimumFractionDigits: 1,
    maximumFractionDigits: 1
  }).format(0.755);
}
const currencies = [["en-US","USD",1234.56],["de-DE","EUR",1234.56],
  ["ja-JP","JPY",1235],["ar-EG","EGP",1234.56],
  ["en-US","KWD",1234.56],["hi-IN","INR",1234.56],
  ["tr-TR","TRY",1234.56],["en-GB","GBP",1234.56]];
for (const [loc, cur, amt] of currencies) {
  out.currency[loc + "_" + cur] = new Intl.NumberFormat(loc, {
    style: "currency", currency: cur}).format(amt);
}
out.compact["ar-EG_1200"] = new Intl.NumberFormat("ar-EG",
  {notation: "compact"}).format(1200);
out.compact["ar-EG_1234567"] = new Intl.NumberFormat("ar-EG",
  {notation: "compact"}).format(1234567);
out.compact["en_2500000000"] = new Intl.NumberFormat("en",
  {notation: "compact"}).format(2500000000);
console.log(JSON.stringify(out));
"""


def normalize_currency(s):
    # ICU wraps RTL currency in bidi marks and uses the
    # fullwidth yen; YEV emits neither. Compare the rest exact.
    for mark in ("‎", "‏", "؜"):
        s = s.replace(mark, "")
    return s.replace("￥", "¥")


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env.get("PATH", "")
    run(["cargo", "build"], cwd=ROOT, env=env)

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        exe = td / "engines5_test"
        run([str(YEVC), "build",
             "tests/wave5_engines/engines5_test.yev",
             "-o", str(exe)], cwd=ROOT)
        out = run([str(exe)])
        for line in out.splitlines():
            if not line.startswith("REF "):
                print(line)
        assert "ENGINES5 TEST PASSED" in out
        refs = parse_refs(out)

        # Animation references.
        for name in ("in-quart", "out-quart", "inout-quart",
                     "in-quint", "out-quint", "inout-quint",
                     "in-elastic", "inout-elastic"):
            for label, t in (("25", 0.25), ("50", 0.5),
                             ("75", 0.75)):
                close(f"ease_{name}_{label}",
                      float(refs[f"ease_{name}_{label}"]),
                      penner(name, t), 1e-5)
        close("steps_none_37", float(refs["steps_none_37"]),
              math.floor(0.37 * 7) / 6, 1e-5)
        close("steps_both_37", float(refs["steps_both_37"]),
              (math.floor(0.37 * 7) + 1) / 8, 1e-5)
        close("damp_500", float(refs["damp_500"]),
              100 * (1 - math.exp(-4 * 0.5)), 1e-4)
        for color, label in ((0xFF0000, "red"), (0x0000FF, "blue")):
            lab = oklab(color)
            for i, comp in enumerate("lab"):
                close(f"oklab_{label}_{comp}",
                      int(refs[f"oklab_{label}_{comp}"]),
                      round(lab[i] * 1000), 2)
        close("oklab_white_l", int(refs["oklab_white_l"]), 1000, 2)
        mid = oklab_to_srgb(tuple(
            (a + b) / 2 for a, b in zip(oklab(0xFF0000),
                                        oklab(0x0000FF))))
        got_mid = int(refs["oklab_mid_red_blue"])
        for shift in (16, 8, 0):
            close(f"oklab_mid_channel_{shift}",
                  (got_mid >> shift) & 255, (mid >> shift) & 255, 2)
        close("spring_millihz", int(refs["spring_millihz"]),
              round(math.sqrt(170) / (2 * math.pi) * 1000), 1)
        close("spring_ratio_milli", int(refs["spring_ratio_milli"]),
              round(20 / (2 * math.sqrt(170)) * 1000), 1)

        # Accessibility references.
        exact("contrast_949494_white",
              int(refs["contrast_949494_white"]),
              contrast_milli(0x949494, 0xFFFFFF))
        exact("contrast_336699_ffcc00",
              int(refs["contrast_336699_ffcc00"]),
              contrast_milli(0x336699, 0xFFCC00))
        exact("composite_half_black_white",
              int(refs["composite_half_black_white"]), 0x808080)
        exact("suggest_999999_on_333333",
              int(refs["suggest_999999_on_333333"]),
              suggest_fg(0x999999, 0x333333, 4500))

        # Weekday references (Python datetime, Mon=0 -> Sun=0).
        for key, (y, m, d) in {
                "weekday_2026_12_25": (2026, 12, 25),
                "weekday_1970_01_01": (1970, 1, 1),
                "weekday_2000_02_29": (2000, 2, 29),
                "weekday_1900_03_01": (1900, 3, 1)}.items():
            exact(key, int(refs[key]),
                  (datetime.date(y, m, d).weekday() + 1) % 7)

        # CLDR references via Node Intl.
        langs = sorted(k[len("plural_"):] for k in refs
                       if k.startswith("plural_"))
        locales = sorted(k[len("numfmt_"):] for k in refs
                         if k.startswith("numfmt_"))
        node_out = run(["node", "-e", NODE_SCRIPT,
                        json.dumps(COUNTS), json.dumps(langs),
                        json.dumps(locales)])
        icu = json.loads(node_out)
        for lang in langs:
            exact(f"plural_{lang}", refs[f"plural_{lang}"],
                  icu["plural"][lang])
        for loc in locales:
            exact(f"numfmt_{loc}", refs[f"numfmt_{loc}"],
                  icu["numfmt"][loc])
            # Percent patterns are CLDR-exact, including the
            # trailing ALM mark for ar-EG/ps-AF/fa-IR.
            want_pct = icu["pctfmt"][loc]
            exact(f"pctfmt_{loc}", refs[f"pctfmt_{loc}"], want_pct)
        for key, ref_key in (
                ("en-US_USD", "cur_en_usd"),
                ("de-DE_EUR", "cur_de_eur"),
                ("ja-JP_JPY", "cur_ja_jpy"),
                ("ar-EG_EGP", "cur_ar_egp"),
                ("hi-IN_INR", "cur_hi_inr"),
                ("tr-TR_TRY", "cur_tr_try"),
                ("en-GB_GBP", "cur_gb_gbp")):
            exact(ref_key, normalize_currency(refs[ref_key]),
                  normalize_currency(icu["currency"][key]))
        # KWD in en-US: ICU shows the code, YEV the Arabic
        # symbol; the amount and exponent must still match.
        exact("cur_en_kwd_amount",
              refs["cur_en_kwd"].replace("د.ك.", "KWD "),
              normalize_currency(icu["currency"]["en-US_KWD"]))
        for key, ref_key in (("ar-EG_1200", "compact_ar_1200"),
                             ("ar-EG_1234567",
                              "compact_ar_1234567"),
                             ("en_2500000000",
                              "compact_en_2500000000")):
            exact(ref_key,
                  refs[ref_key].replace(" ", " "),
                  icu["compact"][key].replace(" ", " "))

        # Outside-developer example.
        exe2 = td / "example"
        run([str(YEVC), "build",
             "examples/animation_accessibility_localization.yev",
             "-o", str(exe2)], cwd=ROOT)
        out2 = run([str(exe2)])
        print(out2)
        for needle in ("locale: ar-EG", "٥ منتجات في السلة",
                       "منتجان في السلة", "١٫٢\u00a0مليون",
                       "٢٥ ديسمبر ٢٠٢٦", "spring settled at: 100",
                       "audit issues: 0",
                       "dialog focus wraps: تأكيد, button"):
            assert needle in out2, needle
        print("example: OK")

        # All-std coexistence.
        mods = sorted(p.name for p in (ROOT / "std").glob("*.yev"))
        probe = ROOT / ".all_std_probe.yev"
        lines = [f'import "std/{m}";' for m in mods]
        lines.append('fn main() -> Int { println("all std ok");'
                     ' return 0; }')
        probe.write_text("\n".join(lines) + "\n")
        exe3 = td / "all_std"
        try:
            run([str(YEVC), "build", str(probe), "-o", str(exe3)],
                cwd=ROOT)
        finally:
            probe.unlink(missing_ok=True)
        out3 = run([str(exe3)])
        assert "all std ok" in out3, out3
        print(f"all_std coexistence: OK ({len(mods)} modules)")
    print("CHECK ENGINES5 PASSED")


if __name__ == "__main__":
    main()
