#!/usr/bin/env python3
"""yev.localization closure check (spec 20.16 + ch.18 + 24.3/24.4
+ mobile localization/accessibility).

Probes std/localization.yev (+ embedded std/locdata.yev),
std/accessibility.yev and the Arabic shaping in std/gfx.yev
against independent references:

- Node Intl (ICU/CLDR): plural cardinal/ordinal/fractional
  categories, number/percent/currency/compact formatting,
  date/time patterns and names, list and relative-time
  patterns, direction, week info, display names, currency
  exponents -- for every one of the 105 supported locales
- ICU calendars: islamic-umalqura, islamic-civil, persian
- FriBidi (libfribidi): UAX #9 embedding levels and visual
  order, Arabic shaping to presentation forms
- unicodedata: bidi classes and mirroring
- catalog/gender/current-locale/MessageFormat behaviour and an
  outside-developer Arabic RTL store-app trial

Documented YEV deviations from CLDR defaults are applied to
the reference before comparing: bare ar/ur use Arabic digits
and separators; generic en LONG date keeps international
order; SHORT dates keep a four-digit year; ar/en list and
relative-time wording keeps YEV punctuation/phrasing (the
CLDR forms are checked separately via loc_format_list_cldr
and loc_relative_time_unit); currency symbols are the plain
common symbol, not CLDR's qualified foreign symbol (US$).

Exit code 0 only when every comparison passes.
"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import unicodedata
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
COUNT = [0]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-4000:])
        print(r.stderr[-4000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    COUNT[0] += 1
    if got != want:
        print(f"MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def check(name, condition):
    COUNT[0] += 1
    if not condition:
        print(f"CHECK FAILED {name}")
        sys.exit(1)


def yev_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def run_yev(source, env=None):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as d:
        path = os.path.join(d, "probe.yev")
        Path(path).write_text(source)
        full_env = dict(os.environ)
        if env:
            full_env.update(env)
        return run([str(YEVC), "run", path], env=full_env)


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if "\t" in line:
            key, _, value = line.partition("\t")
            refs[key] = value
    return refs


if not YEVC.exists():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env.get("PATH", "")
    run(["cargo", "build"], cwd=ROOT, env=env)

LOCALES = run_yev(f'''
import "{ROOT}/std/localization.yev";
fn main() -> Int {{
    let locales = loc_supported_locales();
    var i = 0;
    while i < locales.len() {{
        println("LOC\\t" + locales[i]);
        i = i + 1;
    }}
    return 0;
}}
''')
LOCALES = [line.split("\t", 1)[1]
           for line in LOCALES.splitlines() if "\t" in line]
check("105 supported locales", len(LOCALES) == 105)

COUNTS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15,
          19, 20, 21, 22, 25, 99, 100, 101, 102, 103, 111,
          112, 1000, 1000000, 2000000]
ORD_COUNTS = list(range(0, 131)) + [200, 300, 400, 500, 600,
                                    700, 800, 900, 1000, 1001,
                                    1003, 1006, 1010, 1100]
FRACS = [(5, 1), (15, 1), (25, 1), (35, 1), (1, 1), (0, 1),
         (105, 2), (205, 2)]
COMPACT_VALUES = [999, 1000, 1200, 2000, 3000, 5000, 11000,
                  12345, 123456, 999950, 1000000, 1234567,
                  2000000, 3000000, 11000000, 12345678,
                  123456789, 1234567890, 1234567890123,
                  -2500000]
REL_COUNTS = [-100, -11, -5, -2, -1, 0, 1, 2, 3, 5, 11, 100]

# ---------- YEV probe over every supported locale ----------
locale_list = ", ".join(yev_str(loc) for loc in LOCALES)
counts_list = ", ".join(map(str, COUNTS))
ord_list = ", ".join(map(str, ORD_COUNTS))
compact_list = ", ".join(
    str(v) if v >= 0 else f"0 - {-v}" for v in COMPACT_VALUES)
rel_list = ", ".join(
    str(v) if v >= 0 else f"0 - {-v}" for v in REL_COUNTS)
frac_calls = "\n".join(
    f'        println(loc + "|frac{scaled}_{digits}\\t" + '
    f'loc_plural_category_name('
    f'loc_plural_category_decimal(&loc, {scaled}, {digits})));'
    for scaled, digits in FRACS)
probe = f'''
import "{ROOT}/std/localization.yev";
fn cats(loc: &String, counts: &List<Int>,
        ordinal: Bool) -> String {{
    var out = "";
    var i = 0;
    while i < counts.len() {{
        var category = 5;
        if ordinal {{
            category = loc_ordinal_category(loc, counts[i]);
        }} else {{
            category = loc_plural_category(loc, counts[i]);
        }}
        out += loc_plural_category_name(category) + ",";
        i = i + 1;
    }}
    return out;
}}
fn main() -> Int {{
    var locales: List<String> = [{locale_list}];
    var counts: List<Int> = [{counts_list}];
    var ord_counts: List<Int> = [{ord_list}];
    var compact_values: List<Int> = [{compact_list}];
    var rel_counts: List<Int> = [{rel_list}];
    var li = 0;
    while li < locales.len() {{
        let loc = locales[li].slice(0, locales[li].len());
        println(loc + "|plural\\t" + cats(&loc, &counts, false));
        println(loc + "|ordinal\\t"
            + cats(&loc, &ord_counts, true));
{frac_calls}
        println(loc + "|num\\t"
            + loc_format_decimal(&loc, 1234567.89, 2));
        println(loc + "|numneg\\t"
            + loc_format_decimal(&loc, 0.0 - 1234.5, 1));
        println(loc + "|numsmall\\t"
            + loc_format_int(&loc, 1234));
        println(loc + "|pct\\t" + loc_format_percent(&loc, 755));
        println(loc + "|cur\\t"
            + loc_format_currency_code(&loc, 123456, &"USD"));
        println(loc + "|curneg\\t"
            + loc_format_currency_code(
                &loc, 0 - 123456, &"USD"));
        var ci = 0;
        while ci < compact_values.len() {{
            println(loc + "|compact" + loc_int_to_string(ci)
                + "\\t" + loc_format_compact(
                    &loc, compact_values[ci]));
            ci = ci + 1;
        }}
        println(loc + "|datefull\\t"
            + loc_format_date(&loc, 2026, 12, 5, LOC_DATE_FULL));
        println(loc + "|datelong\\t"
            + loc_format_date(&loc, 2026, 12, 5, LOC_DATE_LONG));
        println(loc + "|datemed\\t" + loc_format_date(
            &loc, 2026, 12, 5, LOC_DATE_MEDIUM));
        println(loc + "|dateshort\\t" + loc_format_date(
            &loc, 2026, 12, 5, LOC_DATE_SHORT));
        println(loc + "|timeshort\\t"
            + loc_format_time(&loc, 13, 5, 9, LOC_TIME_SHORT));
        println(loc + "|timemed\\t"
            + loc_format_time(&loc, 13, 5, 9, LOC_TIME_MEDIUM));
        println(loc + "|timeam\\t"
            + loc_format_time(&loc, 0, 5, 9, LOC_TIME_MEDIUM));
        var months = "";
        var mi = 1;
        while mi <= 12 {{
            months += loc_month_name(&loc, mi) + ",";
            mi = mi + 1;
        }}
        println(loc + "|months\\t" + &months);
        var weekdays = "";
        var wi = 0;
        while wi < 7 {{
            weekdays += loc_weekday_name(&loc, wi) + ",";
            wi = wi + 1;
        }}
        println(loc + "|weekdays\\t" + &weekdays);
        var items2: List<String> = ["a", "b"];
        var items3: List<String> = ["a", "b", "c"];
        var items4: List<String> = ["a", "b", "c", "d"];
        println(loc + "|list2\\t"
            + loc_format_list_cldr(&loc, &items2));
        println(loc + "|list3\\t"
            + loc_format_list_cldr(&loc, &items3));
        println(loc + "|list4\\t"
            + loc_format_list_cldr(&loc, &items4));
        var ri = 0;
        while ri < rel_counts.len() {{
            println(loc + "|relmin" + loc_int_to_string(ri)
                + "\\t" + loc_relative_time_unit(
                    &loc, rel_counts[ri], 1));
            println(loc + "|relday" + loc_int_to_string(ri)
                + "\\t" + loc_relative_time_unit(
                    &loc, rel_counts[ri], 3));
            ri = ri + 1;
        }}
        println(loc + "|dir\\t"
            + loc_int_to_string(loc_direction(&loc)));
        println(loc + "|firstday\\t"
            + loc_int_to_string(loc_first_day_of_week(&loc)));
        var weekend = "";
        var di = 0;
        while di < 7 {{
            if loc_is_weekend(&loc, di) {{
                weekend += loc_int_to_string(di) + ",";
            }}
            di = di + 1;
        }}
        println(loc + "|weekend\\t" + &weekend);
        println(loc + "|name_en\\t"
            + loc_language_display_name(&loc, &"en"));
        println(loc + "|name_ar\\t"
            + loc_language_display_name(&loc, &"ar"));
        var categories = loc_plural_categories(&loc);
        var joined = "";
        var ki = 0;
        while ki < categories.len() {{
            joined += categories[ki].slice(
                0, categories[ki].len()) + ",";
            ki = ki + 1;
        }}
        println(loc + "|categories\\t" + &joined);
        // Parse round-trip of the formatted decimal.
        let formatted = loc_format_decimal(&loc, 1234567.89, 2);
        match loc_parse_decimal(&loc, &formatted) {{
            Some(v) => {{
                if v > 1234567.885 && v < 1234567.895 {{
                    println(loc + "|parse\\tok");
                }} else {{
                    println(loc + "|parse\\tbad");
                }}
            }},
            None => {{
                println(loc + "|parse\\tnone");
            }},
        }};
        li = li + 1;
    }}
    return 0;
}}
'''
yev = parse_refs(run_yev(probe))

# ---------- Node ICU reference ----------
NODE = r"""
const locales = JSON.parse(process.argv[1]);
const counts = JSON.parse(process.argv[2]);
const ordCounts = JSON.parse(process.argv[3]);
const compactValues = JSON.parse(process.argv[4]);
const relCounts = JSON.parse(process.argv[5]);
const fracs = JSON.parse(process.argv[6]);
const out = {};
function partsText(parts, symbol) {
  return parts.map(p => p.type === "currency" ? symbol
    : p.value).join("");
}
for (const loc of locales) {
  const pr = new Intl.PluralRules(loc);
  out[loc + "|plural"] =
    counts.map(n => pr.select(n)).join(",") + ",";
  const ord = new Intl.PluralRules(loc, {type: "ordinal"});
  out[loc + "|ordinal"] =
    ordCounts.map(n => ord.select(n)).join(",") + ",";
  for (const [scaled, digits] of fracs) {
    out[loc + "|frac" + scaled + "_" + digits] =
      pr.select(scaled / Math.pow(10, digits));
  }
  out[loc + "|num"] = new Intl.NumberFormat(loc, {
    minimumFractionDigits: 2, maximumFractionDigits: 2})
    .format(1234567.89);
  out[loc + "|numneg"] = new Intl.NumberFormat(loc, {
    minimumFractionDigits: 1, maximumFractionDigits: 1})
    .format(-1234.5);
  out[loc + "|numsmall"] =
    new Intl.NumberFormat(loc).format(1234);
  out[loc + "|pct"] = new Intl.NumberFormat(loc, {
    style: "percent", minimumFractionDigits: 1,
    maximumFractionDigits: 1}).format(0.755);
  const cur = new Intl.NumberFormat(loc, {
    style: "currency", currency: "USD"});
  out[loc + "|cur"] = partsText(cur.formatToParts(1234.56), "$");
  out[loc + "|curneg"] =
    partsText(cur.formatToParts(-1234.56), "$");
  compactValues.forEach((v, i) => {
    out[loc + "|compact" + i] = new Intl.NumberFormat(loc, {
      notation: "compact"}).format(v);
  });
  for (const [key, style] of [["datefull", "full"],
      ["datelong", "long"], ["datemed", "medium"],
      ["dateshort", "short"]]) {
    const fmt = new Intl.DateTimeFormat(loc, {
      dateStyle: style, timeZone: "UTC"});
    // SHORT keeps a four-digit year in YEV.
    out[loc + "|" + key] = fmt.formatToParts(
      Date.UTC(2026, 11, 5)).map(p => {
        if (p.type === "year" && style === "short"
            && [...p.value].length <= 2) {
          const longParts = new Intl.DateTimeFormat(loc, {
            dateStyle: "long", timeZone: "UTC"})
            .formatToParts(Date.UTC(2026, 11, 5));
          return longParts.find(x => x.type === "year").value;
        }
        return p.value;
      }).join("");
  }
  out[loc + "|timeshort"] = new Intl.DateTimeFormat(loc, {
    timeStyle: "short", timeZone: "UTC"})
    .format(Date.UTC(2026, 11, 5, 13, 5, 9));
  out[loc + "|timemed"] = new Intl.DateTimeFormat(loc, {
    timeStyle: "medium", timeZone: "UTC"})
    .format(Date.UTC(2026, 11, 5, 13, 5, 9));
  out[loc + "|timeam"] = new Intl.DateTimeFormat(loc, {
    timeStyle: "medium", timeZone: "UTC"})
    .format(Date.UTC(2026, 11, 5, 0, 5, 9));
  const calendar = new Intl.DateTimeFormat(loc)
    .resolvedOptions().calendar;
  let months = "";
  for (let m = 0; m < 12; m++) {
    const sampleMonth = calendar === "persian" ? m + 3 : m;
    months += new Intl.DateTimeFormat(loc, {
      month: "long", timeZone: "UTC"})
      .format(Date.UTC(2026, sampleMonth, 15)) + ",";
  }
  out[loc + "|months"] = months;
  let weekdays = "";
  for (let d = 0; d < 7; d++) {
    weekdays += new Intl.DateTimeFormat(loc, {
      weekday: "long", timeZone: "UTC"})
      .format(Date.UTC(2026, 11, 20 + d)) + ",";
  }
  out[loc + "|weekdays"] = weekdays;
  const lf = new Intl.ListFormat(loc);
  out[loc + "|list2"] = lf.format(["a", "b"]);
  out[loc + "|list3"] = lf.format(["a", "b", "c"]);
  out[loc + "|list4"] = lf.format(["a", "b", "c", "d"]);
  const rtf = new Intl.RelativeTimeFormat(loc,
    {numeric: "always"});
  relCounts.forEach((n, i) => {
    out[loc + "|relmin" + i] = rtf.format(n, "minute");
    out[loc + "|relday" + i] = rtf.format(n, "day");
  });
  const locObj = new Intl.Locale(loc);
  const ti = locObj.getTextInfo();
  out[loc + "|dir"] = ti.direction === "rtl" ? "1" : "0";
  const week = locObj.getWeekInfo();
  out[loc + "|firstday"] = String(week.firstDay % 7);
  out[loc + "|weekend"] = week.weekend
    .map(d => d % 7).sort().join(",") + ",";
  out[loc + "|name_en"] = new Intl.DisplayNames(["en"],
    {type: "language"}).of(loc.split("-")[0]);
  out[loc + "|name_ar"] = new Intl.DisplayNames(["ar"],
    {type: "language"}).of(loc.split("-")[0]);
  out[loc + "|categories"] =
    pr.resolvedOptions().pluralCategories.join(",") + ",";
  out[loc + "|parse"] = "ok";
}
console.log(JSON.stringify(out));
"""
ref = json.loads(run(["node", "-e", NODE, json.dumps(LOCALES),
                      json.dumps(COUNTS), json.dumps(ORD_COUNTS),
                      json.dumps(COMPACT_VALUES),
                      json.dumps(REL_COUNTS), json.dumps(FRACS)]))


def arabize(text, base):
    """Apply the bare ar/ur digit deviation to a reference."""
    out = []
    for ch in text:
        if ch.isascii() and ch.isdigit():
            out.append(chr(base + int(ch)))
        elif ch == ",":
            out.append("\u066c")
        elif ch == ".":
            out.append("\u066b")
        else:
            out.append(ch)
    return "".join(out)


for key in sorted(ref):
    locale, _, kind = key.partition("|")
    want = ref[key]
    if locale == "ar" and kind not in (
            "plural", "ordinal", "dir", "firstday", "weekend",
            "name_en", "name_ar", "categories", "parse",
            "months", "weekdays", "list2", "list3", "list4") \
            and not kind.startswith("frac"):
        # CLDR ar defaults to Latin digits; YEV bare ar uses
        # Arabic-Indic digits and Arabic separators. Patterns
        # (percent/currency/relative/compact) come from the
        # ar-EG record shape, so compare against ar-EG instead.
        want = ref.get("ar-EG|" + kind, want)
        # Bare ar keeps the plain "-{N}" negative pattern.
        if kind in ("numneg", "pct", "cur", "curneg",
                    "compact19"):
            want = want.replace("\u061c", "").replace(
                "\u200f", "")
    if locale == "ur" and kind not in (
            "plural", "ordinal", "dir", "firstday", "weekend",
            "name_en", "name_ar", "categories", "parse",
            "months", "weekdays", "list2", "list3", "list4") \
            and not kind.startswith("frac"):
        want = arabize(want, 0x06F0)
        if kind == "pct":
            want = want.replace("%", "\u066a")
        if kind in ("cur", "curneg"):
            # Pattern deviation: amount, NBSP, symbol.
            sign = "-" if kind == "curneg" else ""
            amount = arabize("1,234.56", 0x06F0)
            want = f"{sign}{amount}\u00a0$"
        if kind == "numneg":
            want = "-" + arabize("1,234.5", 0x06F0)
        if kind in ("curneg", "compact19"):
            # Bare ur keeps the plain "-{N}" negative pattern.
            want = want.replace("\u200e", "")
    if locale == "en" and kind == "datelong":
        want = "5 December 2026"
    exact(key, yev.get(key), want)
print(f"ICU locale comparisons: {COUNT[0]} PASS")

# ---------- calendars vs ICU ----------
cal_probe = f'''
import "{ROOT}/std/localization.yev";
fn main() -> Int {{
    var year = 2019;
    while year <= 2031 {{
        var month = 1;
        while month <= 12 {{
            let h = loc_gregorian_to_hijri(
                year, month, 15, true);
            println("hijri" + loc_int_to_string(year) + "-"
                + loc_int_to_string(month) + "\\t"
                + loc_int_to_string(h.0) + "-"
                + loc_int_to_string(h.1) + "-"
                + loc_int_to_string(h.2));
            let t = loc_gregorian_to_hijri(
                year, month, 15, false);
            println("tabular" + loc_int_to_string(year) + "-"
                + loc_int_to_string(month) + "\\t"
                + loc_int_to_string(t.0) + "-"
                + loc_int_to_string(t.1) + "-"
                + loc_int_to_string(t.2));
            let p = loc_gregorian_to_persian(year, month, 15);
            println("persian" + loc_int_to_string(year) + "-"
                + loc_int_to_string(month) + "\\t"
                + loc_int_to_string(p.0) + "-"
                + loc_int_to_string(p.1) + "-"
                + loc_int_to_string(p.2));
            // Round-trips.
            let g1 = loc_hijri_to_gregorian(h.0, h.1, h.2, true);
            let g2 = loc_persian_to_gregorian(p.0, p.1, p.2);
            if g1.0 != year || g1.1 != month || g1.2 != 15
                || g2.0 != year || g2.1 != month
                || g2.2 != 15 {{
                println("roundtrip\\tbad");
            }}
            month = month + 1;
        }}
        year = year + 1;
    }}
    println("roundtrip\\tok");
    return 0;
}}
'''
cal_yev = parse_refs(run_yev(cal_probe))
NODE_CAL = r"""
const out = {};
for (const [key, calendar] of [["hijri", "islamic-umalqura"],
    ["tabular", "islamic-civil"], ["persian", "persian"]]) {
  const fmt = new Intl.DateTimeFormat(
    "en-u-ca-" + calendar,
    {day: "numeric", month: "numeric", year: "numeric",
     timeZone: "UTC"});
  for (let year = 2019; year <= 2031; year++) {
    for (let month = 1; month <= 12; month++) {
      const parts = fmt.formatToParts(
        Date.UTC(year, month - 1, 15));
      const get = t => parts.find(p => p.type === t).value;
      out[key + year + "-" + month] =
        get("year") + "-" + get("month") + "-" + get("day");
    }
  }
}
console.log(JSON.stringify(out));
"""
cal_ref = json.loads(run(["node", "-e", NODE_CAL]))
for key in sorted(cal_ref):
    exact("calendar " + key, cal_yev.get(key), cal_ref[key])
exact("calendar roundtrip", cal_yev.get("roundtrip"), "ok")
print(f"calendar comparisons total: {COUNT[0]} PASS")

# ---------- currency exponents vs ICU ----------
NODE_CUR = r"""
const out = {};
for (const code of Intl.supportedValuesOf("currency")) {
  out[code] = new Intl.NumberFormat("en", {
    style: "currency", currency: code})
    .resolvedOptions().maximumFractionDigits;
}
console.log(JSON.stringify(out));
"""
cur_ref = json.loads(run(["node", "-e", NODE_CUR]))
cur_lines = "\n".join(
    f'    println("{code}\\t" + loc_int_to_string('
    f'loc_currency_exponent(&"{code}")));'
    for code in sorted(cur_ref))
cur_yev = parse_refs(run_yev(f'''
import "{ROOT}/std/localization.yev";
fn main() -> Int {{
{cur_lines}
    return 0;
}}
'''))
for code in sorted(cur_ref):
    exact("exponent " + code, cur_yev.get(code),
          str(cur_ref[code]))
print(f"currency comparisons total: {COUNT[0]} PASS")

# ---------- bidi vs FriBidi + unicodedata ----------
BIDI_SAMPLES = [
    "abc", "אבג", "العربية", "abc אבג def", "אבג abc אבג",
    "السعر 50 دولار", "price (50) USD", "(אבג)",
    "abc 123 אבג", "אבג 123 abc", "a\u202eb\u202cc",
    "x\u2066אבג\u2069y", "x\u2067abc\u2069y", "123",
    "אבג!", "!אבג", "abc, אבג.", "١٢٣ abc", "אבג-123",
    "$50 אבג", "abc (אבג) def", "אבג (abc) אבג",
    "a\u2068אבג\u2069b", "مرحبا بالعالم 2026!",
    "Hello مرحبا world", "1,234.56", "אבג 1,234 אבג",
    "abc\u200fאבג", "אבג\u200eabc",
]
fb = ctypes.CDLL("libfribidi.so.0")


def fribidi_levels_visual(text):
    cps = [ord(c) for c in text]
    n = len(cps)
    chars = (ctypes.c_uint32 * n)(*cps)
    types = (ctypes.c_int * n)()
    brackets = (ctypes.c_int * n)()
    fb.fribidi_get_bidi_types(chars, n, types)
    fb.fribidi_get_bracket_types(chars, n, types, brackets)
    levels = (ctypes.c_int8 * n)()
    par_dir = ctypes.c_int(0x00020000)  # FRIBIDI_PAR_ON-ish
    # FRIBIDI_PAR_ON value: from fribidi-bidi-types.h the ON
    # type value; use WLTR/WRTL weak by trying ON constant
    # discovered from the header at runtime below.
    par_dir = ctypes.c_int(FRIBIDI_PAR_ON)
    fb.fribidi_get_par_embedding_levels_ex(
        types, brackets, n, ctypes.byref(par_dir), levels)
    visual = (ctypes.c_uint32 * n)(*cps)
    levels_copy = (ctypes.c_int8 * n)(*levels)
    fb.fribidi_reorder_line(0, types, n, 0, par_dir,
                            levels_copy, visual, None)
    visual_text = "".join(chr(c) for c in visual)
    # FriBidi reorder does not mirror; UAX #9 L4 mirroring is
    # a separate step YEV applies. Apply it to the reference
    # when every bracket sits at an odd level (the samples
    # never mix bracket levels).
    mirrors = {"(": ")", ")": "(", "[": "]", "]": "[",
               "{": "}", "}": "{", "<": ">", ">": "<",
               "\u00ab": "\u00bb", "\u00bb": "\u00ab"}
    bracket_levels = [levels[i] for i, c in enumerate(text)
                      if c in mirrors]
    if bracket_levels and all(l % 2 == 1
                              for l in bracket_levels):
        visual_text = "".join(mirrors.get(c, c)
                              for c in visual_text)
    elif bracket_levels and any(l % 2 == 1
                                for l in bracket_levels):
        raise AssertionError("mixed bracket levels in sample")
    return list(levels), visual_text


# FRIBIDI_PAR_ON = FRIBIDI_TYPE_ON_VAL = FRIBIDI_MASK_NEUTRAL
# (0x40) in fribidi-bidi-types.h: base direction from the
# first strong character, like YEV auto.
FRIBIDI_PAR_ON = 0x40

bidi_lines = []
for i, sample in enumerate(BIDI_SAMPLES):
    bidi_lines.append(
        f'    samples.push({yev_str(sample)});')
bidi_probe = f'''
import "{ROOT}/std/localization.yev";
fn cps(s: &String) -> String {{
    var out = "";
    let decoded = loc_utf8_decode(s);
    var i = 0;
    while i < decoded.len() {{
        out += loc_int_to_string(decoded[i]) + ",";
        i = i + 1;
    }}
    return out;
}}
fn main() -> Int {{
    var samples: List<String> = [];
{chr(10).join(bidi_lines)}
    var i = 0;
    while i < samples.len() {{
        let levels = loc_bidi_levels_auto(&samples[i]);
        var joined = "";
        var j = 0;
        while j < levels.len() {{
            joined += loc_int_to_string(levels[j]) + ",";
            j = j + 1;
        }}
        println("levels" + loc_int_to_string(i) + "\\t"
            + &joined);
        println("visual" + loc_int_to_string(i) + "\\t"
            + cps(&loc_bidi_visual_auto(&samples[i])));
        i = i + 1;
    }}
    return 0;
}}
'''
bidi_yev = parse_refs(run_yev(bidi_probe))
for i, sample in enumerate(BIDI_SAMPLES):
    levels, visual = fribidi_levels_visual(sample)
    # YEV reports -1 for X9-removed formatting characters;
    # FriBidi keeps a level for them. Compare the rest.
    yev_levels = [int(x) for x in
                  bidi_yev[f"levels{i}"].rstrip(",").split(",")]
    for pos, (got, want) in enumerate(zip(yev_levels, levels)):
        if got == -1:
            continue
        exact(f"bidi levels {i}[{pos}] {sample!r}", got, want)
    yev_visual = "".join(
        chr(int(x)) for x in
        bidi_yev[f"visual{i}"].rstrip(",").split(",") if x)
    # YEV visual drops X9 formatting characters; FriBidi
    # reorder keeps them in place.
    fb_visual = "".join(
        c for c in visual
        if unicodedata.bidirectional(c) not in
        ("LRE", "RLE", "LRO", "RLO", "PDF", "BN"))
    exact(f"bidi visual {i} {sample!r}", yev_visual, fb_visual)

# Bidi classes vs unicodedata for sampled codepoints.
CLASS_SAMPLES = list(range(0x20, 0x7F)) + [
    0x5D0, 0x5B0, 0x627, 0x660, 0x6F0, 0x901, 0x901 + 0x600,
    0x4E2D, 0x3042, 0xAC00, 0x3B1, 0x430, 0x200E, 0x200F,
    0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067,
    0x2068, 0x2069, 0x00AD, 0x0601, 0x08E2, 0xFB50, 0xFE8D,
]
class_lines = "\n".join(
    f'    println("{cp}\\t" + loc_bidi_class_name('
    f'loc_bidi_class({cp})));' for cp in CLASS_SAMPLES)
class_yev = parse_refs(run_yev(f'''
import "{ROOT}/std/localization.yev";
fn main() -> Int {{
{class_lines}
    return 0;
}}
'''))
for cp in CLASS_SAMPLES:
    want = unicodedata.bidirectional(chr(cp)) or "L"
    exact(f"bidi class U+{cp:04X}", class_yev.get(str(cp)), want)
print(f"bidi comparisons total: {COUNT[0]} PASS")

# ---------- Arabic shaping vs FriBidi ----------
SHAPE_WORDS = [
    "سلام", "العربية", "لا", "لآ", "لأ", "لإ", "بسم",
    "مدرسة", "کتاب", "پاکستان", "چائے", "گھر", "ڑ", "ؤ",
    "ئ", "ى", "ة", "ب\u200cب", "ب\u200dب", "بَسم",
    "ـبـ", "لَا", "السلام عليكم", "می‌خواهم", "اردو",
    "پشتو", "کوردی", "ٱلسَّلَامُ",
]
shape_lines = "\n".join(
    f'    words.push({yev_str(word)});' for word in SHAPE_WORDS)
shape_probe = f'''
import "{ROOT}/std/localization.yev";
import "{ROOT}/std/gfx.yev";
fn cps(s: &String) -> String {{
    var out = "";
    let decoded = loc_utf8_decode(s);
    var i = 0;
    while i < decoded.len() {{
        out += loc_int_to_string(decoded[i]) + ",";
        i = i + 1;
    }}
    return out;
}}
fn main() -> Int {{
    var words: List<String> = [];
{shape_lines}
    var i = 0;
    while i < words.len() {{
        println("shape" + loc_int_to_string(i) + "\\t"
            + cps(&gfx_arabic_shape(&words[i])));
        i = i + 1;
    }}
    return 0;
}}
'''
shape_yev = parse_refs(run_yev(shape_probe))


def fribidi_shape(text):
    cps = [ord(c) for c in text]
    n = len(cps)
    chars = (ctypes.c_uint32 * n)(*cps)
    types = (ctypes.c_int * n)()
    fb.fribidi_get_bidi_types(chars, n, types)
    levels = (ctypes.c_int8 * n)()
    par_dir = ctypes.c_int(FRIBIDI_PAR_ON)
    brackets = (ctypes.c_int * n)()
    fb.fribidi_get_bracket_types(chars, n, types, brackets)
    fb.fribidi_get_par_embedding_levels_ex(
        types, brackets, n, ctypes.byref(par_dir), levels)
    joining = (ctypes.c_int8 * n)()
    fb.fribidi_get_joining_types(chars, n, joining)
    fb.fribidi_join_arabic(types, n, levels, joining)
    visual = (ctypes.c_uint32 * n)(*cps)
    # FRIBIDI_FLAG_SHAPE_ARAB_PRES | LIGA: values from header.
    fb.fribidi_shape_arabic(
        FRIBIDI_SHAPE_FLAGS, levels, n, joining, visual)
    return list(visual)


FRIBIDI_SHAPE_FLAGS = 0
for header in Path("/usr/include/fribidi").glob("*.h"):
    text = header.read_text(errors="ignore")
    for name in ("FRIBIDI_FLAG_SHAPE_ARAB_PRES",
                 "FRIBIDI_FLAG_SHAPE_ARAB_LIGA"):
        for line in text.splitlines():
            if name in line and "#define" in line:
                FRIBIDI_SHAPE_FLAGS |= int(
                    line.split()[-1].strip("()"), 0)

for i, word in enumerate(SHAPE_WORDS):
    got = [int(x) for x in
           shape_yev[f"shape{i}"].rstrip(",").split(",") if x]
    want = fribidi_shape(word)
    # FriBidi keeps ZWJ/ZWNJ and marks in place and may not
    # form lam-alef across a mark; YEV drops nothing either.
    # Compare after removing ZWJ/ZWNJ from both.
    got = [c for c in got if c not in (0x200C, 0x200D)]
    # FriBidi keeps a U+FEFF placeholder where a lam-alef
    # ligature absorbed a character; YEV emits just the
    # ligature.
    want = [c for c in want
            if c not in (0x200C, 0x200D, 0xFEFF)]
    # Documented deviation: YEV forms the mandatory lam-alef
    # ligature across a vowel mark (as HarfBuzz does);
    # FriBidi does not ligate there. Rewrite the reference
    # lam-form + mark + alef-final sequence to ligature+mark.
    rewritten = []
    i = 0
    while i < len(want):
        if (i + 2 < len(want)
                and want[i] in (0xFEDF, 0xFEE0)
                and 0x064B <= want[i + 1] <= 0x0652
                and want[i + 2] == 0xFE8E):
            rewritten.append(
                0xFEFB if want[i] == 0xFEDF else 0xFEFC)
            rewritten.append(want[i + 1])
            i += 3
        else:
            rewritten.append(want[i])
            i += 1
    want = rewritten
    exact(f"shaping {word!r}", got, want)
print(f"shaping comparisons total: {COUNT[0]} PASS")

# ---------- behaviour: catalog, gender, MessageFormat,
# ---------- negotiation, current locale, accessibility ----------
behaviour = f'''
import "{ROOT}/std/localization.yev";
import "{ROOT}/std/accessibility.yev";
fn main() -> Int {{
    var cat = loc_new(&"en");
    loc_add(&mut cat, &"en", &"hello", &"Hello {{name}}");
    loc_add(&mut cat, &"ar", &"hello", &"مرحبًا {{name}}");
    loc_add(&mut cat, &"en", &"files.one", &"{{count}} file");
    loc_add(&mut cat, &"en", &"files.other",
            &"{{count}} files");
    loc_add(&mut cat, &"ar", &"files.zero", &"لا ملفات");
    loc_add(&mut cat, &"ar", &"files.one", &"ملف واحد");
    loc_add(&mut cat, &"ar", &"files.two", &"ملفان");
    loc_add(&mut cat, &"ar", &"files.few",
            &"{{count}} ملفات");
    loc_add(&mut cat, &"ar", &"files.many",
            &"{{count}} ملفًا");
    loc_add(&mut cat, &"ar", &"files.other",
            &"{{count}} ملف");
    loc_add(&mut cat, &"ar", &"welcome.female",
            &"أهلًا بكِ");
    loc_add(&mut cat, &"ar", &"welcome.male", &"أهلًا بكَ");
    loc_add(&mut cat, &"ar", &"welcome.other", &"أهلًا بكم");
    println("tr\\t" + loc_tr(&cat, &"ar-EG", &"hello"));
    println("plural0\\t" + loc_plural(&cat, &"ar", &"files", 0));
    println("plural2\\t" + loc_plural(&cat, &"ar", &"files", 2));
    println("plural5\\t" + loc_plural(&cat, &"ar", &"files", 5));
    println("plural11\\t"
        + loc_plural(&cat, &"ar", &"files", 11));
    println("plural100\\t"
        + loc_plural(&cat, &"ar", &"files", 100));
    println("gender_f\\t" + loc_tr_gender(
        &cat, &"ar", &"welcome", LOC_GENDER_FEMALE));
    println("gender_m\\t" + loc_tr_gender(
        &cat, &"ar", &"welcome", LOC_GENDER_MALE));
    println("missing\\t" + loc_tr(&cat, &"ar", &"nope"));
    // Export/import round-trip.
    let exported = loc_catalog_export(&cat, &"ar");
    var cat2 = loc_new(&"en");
    let imported = loc_catalog_import(
        &mut cat2, &"ar", &exported);
    println("imported\\t" + loc_int_to_string(imported));
    println("roundtrip\\t"
        + loc_plural(&cat2, &"ar", &"files", 5));
    // Validation: complete ar, incomplete de.
    let issues_ar = loc_catalog_validate(&cat, &"en", &"ar");
    println("issues_ar\\t" + loc_int_to_string(issues_ar.len()));
    loc_add(&mut cat, &"de", &"hello", &"Hallo");
    let issues_de = loc_catalog_validate(&cat, &"en", &"de");
    var joined = "";
    var i = 0;
    while i < issues_de.len() {{
        joined += issues_de[i].slice(0, issues_de[i].len())
            + ";";
        i = i + 1;
    }}
    println("issues_de\\t" + &joined);
    // MessageFormat.
    var names: List<String> = ["count", "gender", "price"];
    var values: List<String> = ["5", "female", "1234.56"];
    println("mf_offset\\t" + loc_message_format(&"en",
        &"{{count, plural, offset:1 =0 {{none}} one {{you and # other}} other {{you and # others}}}}",
        &names, &values));
    values[0] = "1.5";
    println("mf_frac\\t" + loc_message_format(&"ar-EG",
        &"{{count, plural, one {{واحد}} other {{#}}}}",
        &names, &values));
    println("mf_nested\\t" + loc_message_format(&"en",
        &"{{count, plural, other {{{{gender, select, female {{She has #}} other {{They have #}}}}}}}}",
        &names, &values));
    println("mf_currency\\t" + loc_message_format(&"ar-EG",
        &"{{price, number, ::currency/EGP}}", &names, &values));
    println("mf_ordinal\\t" + loc_message_format(&"en",
        &"{{count, selectordinal, one {{#st}} two {{#nd}} few {{#rd}} other {{#th}}}}",
        &["count"], &["23"]));
    // Negotiation.
    var available: List<String> = ["en", "ar-EG", "fr"];
    println("negotiate\\t" + loc_negotiate(
        &available, &"de, ar;q=0.9, en;q=0.8", &"en"));
    println("negotiate_q0\\t" + loc_negotiate(
        &available, &"ar-EG;q=0, fr;q=0.5", &"en"));
    // Direction and script.
    println("dir_ar_latn\\t"
        + loc_int_to_string(loc_direction(&"ar-Latn")));
    println("dir_az_arab\\t"
        + loc_int_to_string(loc_direction(&"az-Arab")));
    println("dir_ug\\t"
        + loc_int_to_string(loc_direction(&"ug")));
    println("script\\t" + loc_script_of_text(&"مرحبًا"));
    println("graphemes\\t" + loc_int_to_string(
        loc_grapheme_count(&"a\\u{{1f468}}\\u{{200d}}\\u{{1f469}}\\u{{200d}}\\u{{1f467}}b")));
    println("pseudo\\t" + loc_pseudo_localize(&"Save file"));
    println("current\\t" + loc_current_locale());
    // Accessibility.
    var tree = a11y_new();
    let save = a11y_add(
        &mut tree, 0 - 1, A11Y_ROLE_BUTTON, &"حفظ");
    let wifi = a11y_add(
        &mut tree, 0 - 1, A11Y_ROLE_SWITCH, &"واي فاي");
    a11y_set_checked(&mut tree, wifi, 1);
    println("a11y_ar\\t"
        + a11y_describe_locale(&tree, wifi, &"ar-EG"));
    println("a11y_label\\t" + a11y_describe_locale(
        &tree, save, &"ar-EG"));
    a11y_announce_for_accessibility(&mut tree, &"تم الحفظ");
    a11y_announce_assertive(&mut tree, &"خطأ");
    match a11y_poll_announcement(&mut tree) {{
        Some(m) => {{ println("announce1\\t" + &m); }},
        None => {{ println("announce1\\tnone"); }},
    }};
    match a11y_poll_announcement(&mut tree) {{
        Some(m) => {{ println("announce2\\t" + &m); }},
        None => {{ println("announce2\\tnone"); }},
    }};
    var settings = a11y_settings_default();
    settings.text_scale_milli = 2000;
    settings.reduced_motion = true;
    println("a11y_scale\\t" + loc_int_to_string(
        a11y_scaled_font_size(&settings, 16000)));
    println("a11y_motion\\t" + loc_int_to_string(
        a11y_animation_duration(&settings, 300)));
    return 0;
}}
'''
beh = parse_refs(run_yev(behaviour,
                         env={"LANG": "ar_EG.UTF-8",
                              "LC_ALL": "", "LC_MESSAGES": ""}))
# LC_ALL empty string may be treated as set-but-empty by the
# probe; loc_current_locale skips unparsable values.
exact("tr fallback", beh.get("tr"), "مرحبًا {name}")
exact("plural zero", beh.get("plural0"), "لا ملفات")
exact("plural two", beh.get("plural2"), "ملفان")
exact("plural few", beh.get("plural5"), "٥ ملفات")
exact("plural many", beh.get("plural11"), "١١ ملفًا")
exact("plural other", beh.get("plural100"), "١٠٠ ملف")
exact("gender female", beh.get("gender_f"), "أهلًا بكِ")
exact("gender male", beh.get("gender_m"), "أهلًا بكَ")
exact("missing key", beh.get("missing"), "nope")
check("catalog import count",
      int(beh.get("imported", "0")) >= 8)
exact("catalog roundtrip", beh.get("roundtrip"), "٥ ملفات")
exact("validate ar complete", beh.get("issues_ar"), "0")
check("validate de placeholder",
      "placeholder:hello" in beh.get("issues_de", ""))
check("validate de plural",
      "plural:files" in beh.get("issues_de", ""))
exact("mf offset", beh.get("mf_offset"), "you and 4 others")
exact("mf fractional", beh.get("mf_frac"), "١٫٥")
exact("mf nested pound", beh.get("mf_nested"), "She has 1.5")
check("mf currency", "ج.م." in beh.get("mf_currency", ""))
exact("mf ordinal", beh.get("mf_ordinal"), "23rd")
exact("negotiate", beh.get("negotiate"), "ar-EG")
exact("negotiate q0", beh.get("negotiate_q0"), "fr")
exact("dir ar-Latn", beh.get("dir_ar_latn"), "0")
exact("dir az-Arab", beh.get("dir_az_arab"), "1")
exact("dir ug", beh.get("dir_ug"), "1")
exact("script", beh.get("script"), "Arabic")
exact("graphemes", beh.get("graphemes"), "3")
check("pseudo expands", beh.get("pseudo", "").startswith("[!!"))
exact("current locale", beh.get("current"), "ar-EG")
exact("a11y ar describe", beh.get("a11y_ar"),
      "واي فاي، مفتاح تبديل، مفعّل")
exact("a11y ar button", beh.get("a11y_label"), "حفظ، زر")
exact("announce assertive first", beh.get("announce1"), "خطأ")
exact("announce polite second", beh.get("announce2"), "تم الحفظ")
exact("a11y text scale", beh.get("a11y_scale"), "32000")
exact("a11y reduced motion", beh.get("a11y_motion"), "0")
print(f"behaviour comparisons total: {COUNT[0]} PASS")

# ---------- outside-developer trial: Arabic RTL store app --
trial = run_yev(f'''
import "{ROOT}/std/localization.yev";
import "{ROOT}/std/accessibility.yev";
fn main() -> Int {{
    // A store app written by an outside developer: negotiate
    // the locale, render cart/price/date/relative strings,
    // describe the screen to a screen reader, and validate
    // the Arabic translation before shipping.
    var available: List<String> = ["en", "ar-EG", "de"];
    let locale = loc_negotiate(
        &available, &"ar-EG,ar;q=0.9,en;q=0.8", &"en");
    var cat = loc_new(&"en");
    loc_add(&mut cat, &"en", &"cart",
        &"{{count, plural, =0 {{Your cart is empty}} one {{# item}} other {{# items}}}}");
    loc_add(&mut cat, &"ar", &"cart",
        &"{{count, plural, zero {{سلة التسوق فارغة}} one {{منتج واحد في السلة}} two {{منتجان في السلة}} few {{# منتجات في السلة}} many {{# منتجًا في السلة}} other {{# منتج في السلة}}}}");
    loc_add(&mut cat, &"en", &"total", &"Total: {{price}}");
    loc_add(&mut cat, &"ar", &"total",
        &"المجموع: {{price}}");
    var names: List<String> = ["count"];
    var values: List<String> = ["5"];
    println(loc_tr_message(&cat, &locale, &"cart",
                           &names, &values));
    values[0] = "2";
    println(loc_tr_message(&cat, &locale, &"cart",
                           &names, &values));
    var price_names: List<String> = ["price"];
    var price_values: List<String> = [
        loc_format_currency_code(&locale, 123456, &"EGP")];
    println(loc_tr_args(&cat, &locale, &"total",
                        &price_names, &price_values));
    println("التوصيل: " + loc_format_date(
        &locale, 2026, 12, 25, LOC_DATE_FULL));
    println("هجري: " + loc_format_date(
        &"ar-EG-u-ca-islamic-umalqura", 2026, 12, 25,
        LOC_DATE_LONG));
    println(loc_relative_time(&locale, 0 - 7200));
    var items: List<String> = ["تفاح", "موز", "برتقال"];
    println(loc_format_list(&locale, &items));
    println("الاتجاه: " + loc_int_to_string(
        loc_direction(&locale)));
    var tree = a11y_new();
    let checkout = a11y_add(
        &mut tree, 0 - 1, A11Y_ROLE_BUTTON, &"إتمام الشراء");
    a11y_accessible_label(
        &mut tree, checkout, &"إتمام شراء ٥ منتجات");
    println(a11y_describe_locale(&tree, checkout, &locale));
    a11y_announce_for_accessibility(&mut tree, &"تمت إضافة منتج");
    match a11y_poll_announcement(&mut tree) {{
        Some(m) => {{ println("إعلان: " + &m); }},
        None => {{ println("إعلان: لا شيء"); }},
    }};
    let issues = loc_catalog_validate(&cat, &"en", &"ar");
    println("مشاكل الترجمة: "
        + loc_int_to_string(issues.len()));
    return 0;
}}
''')
expected_trial = [
    "٥ منتجات في السلة",
    "منتجان في السلة",
    "المجموع: ‏١٬٢٣٤٫٥٦ ج.م.",
    "التوصيل: الجمعة، ٢٥ ديسمبر ٢٠٢٦",
    "هجري: ١٦ رجب ١٤٤٨ هـ",
    "قبل ساعتين",
    "تفاح، موز و برتقال",
    "الاتجاه: 1",
    "إتمام شراء ٥ منتجات، زر",
    "إعلان: تمت إضافة منتج",
    "مشاكل الترجمة: 0",
]
trial_lines = [line for line in trial.splitlines() if line]
for i, want in enumerate(expected_trial):
    got = trial_lines[i] if i < len(trial_lines) else None
    exact(f"outside trial line {i}", got, want)
print(f"outside trial total: {COUNT[0]} PASS")
print(f"check_closure_localization: {COUNT[0]} comparisons PASS")
