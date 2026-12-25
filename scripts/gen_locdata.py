#!/usr/bin/env python3
"""Generate std/locdata.yev from ICU/CLDR via Node Intl.

The embedded data covers YEV's supported locales (93 languages
plus regional overrides): number symbols and patterns, percent
and currency patterns, compact-number patterns, month/weekday
names (standalone and in-date forms), date/time patterns, list
patterns, relative-time patterns per plural category, week
info, direction, display names, and plural categories. It also
embeds the Umm al-Qura (islamic-umalqura) month lengths for
1300..1600 AH derived from ICU.

Like std/tzdata.yev, the generated file is checked in and no
host locale data is read at build or run time; updating CLDR
data is a library release (regenerate + commit). Record format:
fields separated by U+001F, subfields by U+001E; field order is
documented in the generated file header and in
std/localization.yev (loc_locale_parse).
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LANGUAGES = [
    "af", "am", "ar", "az", "be", "bg", "bn", "bs", "ca", "ckb",
    "cs", "cy", "da", "de", "dv", "el", "en", "es", "et", "eu",
    "fa", "fi", "fil", "fr", "ga", "gl", "gu", "ha", "he", "hi",
    "hr", "hu", "hy", "id", "ig", "is", "it", "ja", "ka", "kk",
    "km", "kn", "ko", "ku", "lt", "lo", "lv", "mk", "ml", "mn",
    "mr", "ms", "mt", "my", "nb", "ne", "nl", "nn", "om", "pa",
    "pl", "ps", "pt", "ro", "ru", "rw", "sd", "si", "sk", "sl",
    "so", "sq", "sr", "st", "sv", "sw", "ta", "te", "tg", "th",
    "ti", "tk", "tn", "tr", "ug", "uk", "ur", "uz", "vi", "xh",
    "yi", "yo", "zh", "zu",
]
OVERRIDES = [
    "ar-EG", "ar-SA", "de-CH", "en-GB", "en-IN", "en-US", "es-419",
    "fr-CA", "pt-PT", "zh-Hans", "zh-Hant",
]
LOCALES = sorted(set(LANGUAGES + OVERRIDES))

NODE_SCRIPT = r"""
const locales = JSON.parse(process.argv[1]);
const FS = "\u001f", SS = "\u001e";
const CATS = ["zero", "one", "two", "few", "many", "other"];
const UNITS = ["second", "minute", "hour", "day", "week",
               "month", "year"];

function digitsOf(loc) {
  const s = new Intl.NumberFormat(loc, {useGrouping: false})
    .format(1234567890);
  // Codepoint of the digit '1' minus one is the digit base for
  // every positional numbering system CLDR uses by default here.
  return s.codePointAt(0) - 1;
}
function numParts(loc, value, opts) {
  return new Intl.NumberFormat(loc, opts).formatToParts(value);
}
function patternFromParts(parts, numericTypes, symbolType) {
  // Replace the numeric run with {N} and the currency symbol
  // with {S}; literals (incl. bidi marks and minus) stay.
  let out = "", inNum = false;
  for (const p of parts) {
    if (numericTypes.includes(p.type)) {
      if (!inNum) { out += "{N}"; inNum = true; }
    } else if (p.type === symbolType) {
      out += "{S}"; inNum = false;
    } else {
      out += p.value; inNum = false;
    }
  }
  return out;
}
function dateTemplate(loc, style, date) {
  const parts = new Intl.DateTimeFormat(loc,
    {dateStyle: style, timeZone: "UTC"}).formatToParts(date);
  let out = "";
  for (const p of parts) {
    if (p.type === "weekday") {
      out += style === "full" ? "{EEEE}" : "{EEE}";
    } else if (p.type === "day") {
      const cps = [...p.value];
      out += cps.length >= 2 &&
        cps[0].codePointAt(0) === digitsOf(loc) ? "{dd}" : "{d}";
    } else if (p.type === "month") {
      const v = p.value;
      const isNum = /^[\p{N}]+$/u.test(v);
      if (!isNum) out += style === "medium" ? "{MMM}" : "{MMMM}";
      else out += [...v].length >= 2 && v.codePointAt(0) ===
        digitsOf(loc) ? "{MM}" : "{M}";
    } else if (p.type === "year") {
      out += [...p.value].length <= 2 ? "{yy}" : "{y}";
    } else if (p.type === "era") {
      out += "{G}";
    } else {
      out += p.value;
    }
  }
  return out;
}
function monthNames(loc, width, inDate) {
  const names = [];
  const calendar = new Intl.DateTimeFormat(loc)
    .resolvedOptions().calendar;
  for (let m = 0; m < 12; m++) {
    // Persian-calendar locales: sample a Gregorian date inside
    // each Persian month (Farvardin starts near 21 March).
    const sampleMonth = calendar === "persian" ? m + 3 : m;
    if (inDate) {
      // Extract from the actual dateStyle patterns: explicit
      // component options pick different month widths in
      // some locales (rw medium uses "Uku.", components use
      // the long name).
      const parts = new Intl.DateTimeFormat(loc,
        {dateStyle: width === "long" ? "long" : "medium",
         timeZone: "UTC"})
        .formatToParts(Date.UTC(2026, sampleMonth, 15));
      const part = parts.find(p => p.type === "month");
      names.push(part ? part.value : "");
    } else {
      names.push(new Intl.DateTimeFormat(loc,
        {month: width, timeZone: "UTC"})
        .format(Date.UTC(2026, sampleMonth, 15)));
    }
  }
  return names;
}
function weekdayNames(loc, width) {
  // 2026-12-20 is a Sunday.
  const names = [];
  for (let d = 0; d < 7; d++) {
    names.push(new Intl.DateTimeFormat(loc,
      {weekday: width, timeZone: "UTC"})
      .format(Date.UTC(2026, 11, 20 + d)));
  }
  return names;
}
function timeTemplate(loc, style) {
  const parts = new Intl.DateTimeFormat(loc,
    {timeStyle: style, timeZone: "UTC"})
    .formatToParts(Date.UTC(2026, 11, 5, 13, 5, 9));
  let out = "";
  for (const p of parts) {
    if (p.type === "hour") {
      // 13:00 is "13" in 24h cycles and "1"/"01" in 12h
      // cycles; a 05:00 sample distinguishes H from HH.
      const numeric = p.value.replace(/\D/g, "");
      const is24 = numeric === "13" ||
        [...p.value].length === 2 &&
        p.value.codePointAt(0) === digitsOf(loc) + 1 &&
        p.value.codePointAt(1) === digitsOf(loc) + 3;
      const early = new Intl.DateTimeFormat(loc,
        {timeStyle: style, timeZone: "UTC"})
        .formatToParts(Date.UTC(2026, 11, 5, 5, 5, 9))
        .find(x => x.type === "hour");
      const padded = early &&
        [...early.value].length >= 2 &&
        early.value.codePointAt(0) === digitsOf(loc);
      out += is24 ? (padded ? "{HH}" : "{H}")
                  : (padded ? "{hh}" : "{h}");
    } else if (p.type === "minute") {
      out += [...p.value].length >= 2 ? "{mm}" : "{m}";
    } else if (p.type === "second") {
      out += [...p.value].length >= 2 ? "{ss}" : "{s}";
    }
    else if (p.type === "dayPeriod") out += "{a}";
    else if (p.type === "timeZoneName") out += "{z}";
    else out += p.value;
  }
  // Some locales render the narrow no-break space before the
  // day period as a plain space in format() output.
  const rendered = new Intl.DateTimeFormat(loc,
    {timeStyle: style, timeZone: "UTC"})
    .format(Date.UTC(2026, 11, 5, 13, 5, 9));
  if (!rendered.includes("\u202f")) {
    out = out.replaceAll("\u202f", " ");
  }
  return out;
}
function dayPeriods(loc) {
  // Flexible day periods vary by hour in some locales
  // (zh-Hant: midnight/morning/noon/evening names), so store
  // the period name for every hour from the medium pattern.
  const out = [];
  for (let hour = 0; hour < 24; hour++) {
    const parts = new Intl.DateTimeFormat(loc,
      {timeStyle: "medium", timeZone: "UTC"})
      .formatToParts(Date.UTC(2026, 11, 5, hour, 5, 9));
    const p = parts.find(x => x.type === "dayPeriod");
    out.push(p ? p.value : "");
  }
  return out;
}
function listPatterns(loc) {
  const lf = new Intl.ListFormat(loc);
  const two = lf.format(["\u0001", "\u0002"]);
  const three = lf.format(["\u0001", "\u0002", "\u0003"]);
  const four = lf.format(["\u0001", "\u0002", "\u0003", "\u0004"]);
  const templ = s => s.replace("\u0001", "{0}")
    .replace("\u0002", "{1}").replace("\u0003", "{2}")
    .replace("\u0004", "{3}");
  // Derive start/middle/end from the 4-item list: the text
  // between items 1-2, 2-3, 3-4. Templates are stored whole
  // for two/three and as separators for longer lists.
  const seps = [];
  const marks = ["\u0001", "\u0002", "\u0003", "\u0004"];
  const prefix = four.slice(0, four.indexOf(marks[0]));
  const suffix = four.slice(four.indexOf(marks[3]) + 1);
  let rest = four;
  for (let i = 0; i < 3; i++) {
    const a = rest.indexOf(marks[i]) + 1;
    const b = rest.indexOf(marks[i + 1]);
    seps.push(rest.slice(a, b));
    rest = rest.slice(b);
  }
  return [templ(two), templ(three), prefix, seps[0], seps[1],
          seps[2], suffix];
}
function relativePatterns(loc) {
  const pr = new Intl.PluralRules(loc);
  const sample = {};
  for (let n = 0; n <= 200; n++) {
    const c = pr.select(n);
    if (!(c in sample)) sample[c] = n;
  }
  if (!("many" in sample) &&
      pr.select(1000000) === "many") sample.many = 1000000;
  const rtf = new Intl.RelativeTimeFormat(loc,
    {numeric: "always"});
  const out = [];
  for (const unit of UNITS) {
    for (const dir of [-1, 1]) {
      for (const cat of CATS) {
        if (!(cat in sample)) { out.push(""); continue; }
        const n = sample[cat];
        const text = rtf.format(dir * n, unit);
        const num = new Intl.NumberFormat(loc).format(n);
        out.push(text.includes(num)
          ? text.replace(num, "{0}") : text);
      }
    }
  }
  const auto = new Intl.RelativeTimeFormat(loc,
    {numeric: "auto"});
  out.push(auto.format(-1, "day"), auto.format(0, "day"),
           auto.format(1, "day"), auto.format(0, "second"));
  return out;
}
function compactPatterns(loc) {
  // For each power p=3..15: divisor exponent (or -1 when the
  // value is not compacted), prefix, default suffix, and
  // suffix variants by plural category of an integer
  // coefficient. Extracted by formatting 1.2*10^p and integer
  // coefficients at the same divisor.
  const fmt = new Intl.NumberFormat(loc, {notation: "compact"});
  const pr = new Intl.PluralRules(loc);
  const base = digitsOf(loc);
  function splitCoeff(text) {
    // Find the coefficient: a run of locale digits possibly
    // containing the decimal/group separators.
    const cps = [...text];
    let start = -1, end = -1;
    for (let i = 0; i < cps.length; i++) {
      const cp = cps[i].codePointAt(0);
      if (cp >= base && cp <= base + 9) {
        if (start < 0) start = i;
        end = i + 1;
      } else if (start >= 0 && end === i &&
                 (cps[i] === "." || cps[i] === "," ||
                  cps[i] === "\u066b" || cps[i] === "\u00a0" ||
                  cps[i] === "\u202f" || cps[i] === "'")) {
        end = i + 1;
      }
    }
    if (start < 0) return null;
    // Trim trailing separators from the coefficient run.
    while (end > start + 1) {
      const cp = cps[end - 1].codePointAt(0);
      if (cp >= base && cp <= base + 9) break;
      end--;
    }
    const coeffText = cps.slice(start, end).join("");
    let digits = "";
    for (const ch of coeffText) {
      const cp = ch.codePointAt(0);
      if (cp >= base && cp <= base + 9) digits += cp - base;
      else if (ch === "." || ch === "," || ch === "\u066b")
        digits += ".";
    }
    return {prefix: cps.slice(0, start).join(""),
            suffix: cps.slice(end).join(""),
            coeff: parseFloat(digits)};
  }
  const out = [];
  for (let p = 3; p <= 15; p++) {
    const value = 1.2 * Math.pow(10, p);
    const parts = splitCoeff(fmt.format(value));
    if (!parts || !isFinite(parts.coeff) || parts.coeff === 0) {
      out.push("-1", "", "", "", "", "", "", "", "");
      continue;
    }
    if (parts.prefix === "" && parts.suffix === "") {
      out.push("-1", "", "", "", "", "", "", "", "");
      continue;
    }
    const divisor = Math.round(Math.log10(value / parts.coeff));
    if (divisor <= 0 || Math.abs(value / parts.coeff -
        Math.pow(10, divisor)) > 1) {
      out.push("-1", "", "", "", "", "", "", "", "");
      continue;
    }
    const variants = {zero: "", one: "", two: "", few: "",
                      many: "", other: ""};
    for (const c of [1, 2, 3, 4, 11, 100]) {
      const v = c * Math.pow(10, divisor);
      if (v < Math.pow(10, p) || v >= Math.pow(10, p + 1))
        continue;
      const sp = splitCoeff(fmt.format(v));
      if (!sp || Math.abs(sp.coeff - c) > 0.01) continue;
      const cat = pr.select(c);
      if (sp.suffix !== parts.suffix || sp.prefix !== parts.prefix)
        variants[cat] = sp.prefix + "\u0002" + sp.suffix;
    }
    out.push(String(divisor), parts.prefix, parts.suffix,
             variants.zero, variants.one, variants.two,
             variants.few, variants.many, variants.other);
  }
  return out;
}

const records = [];
for (const loc of locales) {
  const nf = new Intl.NumberFormat(loc);
  const resolved = nf.resolvedOptions();
  const parts = numParts(loc, 1234567.89,
    {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const group = (parts.find(p => p.type === "group") || {})
    .value || "";
  const decimal = (parts.find(p => p.type === "decimal") || {})
    .value || ".";
  const grouped4 = nf.format(1234);
  const minGrouping = group && grouped4.includes(group) ? 1 : 2;
  // Group sizes from 12345678 integer part lengths.
  const intParts = numParts(loc, 12345678, {})
    .filter(p => p.type === "integer").map(p => [...p.value].length);
  const primary = intParts.length ? intParts[intParts.length - 1] : 3;
  const secondary = intParts.length > 1
    ? intParts[intParts.length - 2] : primary;
  const negPattern = patternFromParts(
    numParts(loc, -1234.5, {}),
    ["integer", "group", "decimal", "fraction"], null);
  const pctOpts = {style: "percent", minimumFractionDigits: 1,
                   maximumFractionDigits: 1};
  const pctPos = patternFromParts(numParts(loc, 0.755, pctOpts),
    ["integer", "group", "decimal", "fraction"], null);
  const pctNeg = patternFromParts(numParts(loc, -0.755, pctOpts),
    ["integer", "group", "decimal", "fraction"], null);
  const curOpts = {style: "currency", currency: "USD"};
  const curPos = patternFromParts(numParts(loc, 1234.56, curOpts),
    ["integer", "group", "decimal", "fraction"], "currency");
  const curNeg = patternFromParts(numParts(loc, -1234.56, curOpts),
    ["integer", "group", "decimal", "fraction"], "currency");
  const date = Date.UTC(2026, 4, 5);
  const locObj = new Intl.Locale(loc);
  const week = locObj.getWeekInfo ? locObj.getWeekInfo()
    : {firstDay: 1, weekend: [6, 7]};
  const ti = locObj.getTextInfo ? locObj.getTextInfo() : null;
  const pr = new Intl.PluralRules(loc);
  const dnSelf = new Intl.DisplayNames([loc], {type: "language"});
  const dnEn = new Intl.DisplayNames(["en"], {type: "language"});
  const dnAr = new Intl.DisplayNames(["ar"], {type: "language"});
  const fields = [
    loc,
    String(digitsOf(loc)),
    group, decimal, String(minGrouping),
    String(primary), String(secondary),
    negPattern, pctPos, pctNeg, curPos, curNeg,
    monthNames(loc, "long", false).join(SS),
    monthNames(loc, "short", false).join(SS),
    monthNames(loc, "long", true).join(SS),
    monthNames(loc, "short", true).join(SS),
    weekdayNames(loc, "long").join(SS),
    weekdayNames(loc, "short").join(SS),
    weekdayNames(loc, "narrow").join(SS),
    dateTemplate(loc, "full", date),
    dateTemplate(loc, "long", date),
    dateTemplate(loc, "medium", date),
    dateTemplate(loc, "short", date),
    timeTemplate(loc, "short"),
    timeTemplate(loc, "medium"),
    dayPeriods(loc).join(SS),
    listPatterns(loc).join(SS),
    relativePatterns(loc).join(SS),
    compactPatterns(loc).join(SS),
    String(week.firstDay),
    week.weekend.join(","),
    ti && ti.direction === "rtl" ? "rtl" : "ltr",
    dnSelf.of(loc.split("-")[0]) || "",
    dnEn.of(loc.split("-")[0]) || "",
    dnAr.of(loc.split("-")[0]) || "",
    pr.resolvedOptions().pluralCategories.join(","),
    resolved.numberingSystem,
    resolved.locale,
    new Intl.DateTimeFormat(loc).resolvedOptions().calendar,
    (() => {
      const parts = new Intl.DateTimeFormat(loc,
        {dateStyle: "full", timeZone: "UTC"})
        .formatToParts(date);
      const era = parts.find(p => p.type === "era");
      return era ? era.value : "";
    })(),
    [0,1,2,3,4,5,6].map(d => {
      const parts = new Intl.DateTimeFormat(loc,
        {dateStyle: "full", timeZone: "UTC"})
        .formatToParts(Date.UTC(2026, 11, 20 + d));
      const part = parts.find(p => p.type === "weekday");
      return part ? part.value : "";
    }).join(SS),
  ];
  records.push(fields.join(FS));
}

// Umm al-Qura month lengths 1300..1600 AH: for each month find
// its length by locating 1st-of-month Gregorian dates through
// the islamic-umalqura calendar conversion in ICU.
const hijriFmt = new Intl.DateTimeFormat(
  "en-u-ca-islamic-umalqura",
  {day: "numeric", month: "numeric", year: "numeric",
   timeZone: "UTC"});
function hijriOf(epochDay) {
  const parts = hijriFmt.formatToParts(epochDay * 86400000);
  const get = t => parseInt(parts.find(p => p.type === t).value);
  return [get("year"), get("month"), get("day")];
}
// Epoch day of 1300-01-01 AH by binary search around 1882 CE.
let lo = Math.floor(Date.UTC(1880, 0, 1) / 86400000);
let hi = Math.floor(Date.UTC(1885, 0, 1) / 86400000);
while (lo < hi) {
  const mid = Math.floor((lo + hi) / 2);
  const [y, m, d] = hijriOf(mid);
  const key = y * 372 + m * 31 + d;
  if (key < 1300 * 372 + 1 * 31 + 1) lo = mid + 1; else hi = mid;
}
const hijriStart = lo;
let monthLengths = "";
let day = hijriStart;
for (let y = 1300; y <= 1600; y++) {
  for (let m = 1; m <= 12; m++) {
    // Length is 29 or 30: check the day 29 days later.
    const [yy, mm, dd] = hijriOf(day + 29);
    const len = (yy === y && mm === m && dd === 30) ? 30 : 29;
    monthLengths += String(len === 30 ? 0 : 9);
    day += len;
  }
}
console.log(JSON.stringify({records, hijriStart, monthLengths,
  icu: process.versions.icu, unicode: process.versions.unicode}));
"""


def yev_string(s):
    out = []
    for ch in s:
        o = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif o < 32 or o == 127:
            out.append("\\u{%x}" % o)
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def main():
    result = subprocess.run(
        ["node", "-e", NODE_SCRIPT, json.dumps(LOCALES)],
        capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        sys.exit(1)
    data = json.loads(result.stdout)
    records = data["records"]
    assert len(records) == len(LOCALES)
    lines = []
    lines.append(
        "// GENERATED by scripts/gen_locdata.py -- do not edit "
        "by hand.")
    lines.append("//")
    lines.append(
        f"// CLDR locale data embedded from ICU "
        f"{data['icu']} (Unicode {data['unicode']}) via Node "
        f"Intl: {len(records)} supported locales")
    lines.append(
        "// (languages plus regional overrides). No host "
        "locale data is")
    lines.append(
        "// read at build or run time; updating is a library "
        "release")
    lines.append("// (regenerate + commit), like std/tzdata.yev.")
    lines.append("//")
    lines.append(
        "// Record fields (U+001F separated; U+001E separates "
        "subfields):")
    lines.append(
        "//  0 tag, 1 digit base codepoint, 2 group separator,")
    lines.append(
        "//  3 decimal separator, 4 minimum grouping digits,")
    lines.append(
        "//  5 primary group size, 6 secondary group size,")
    lines.append(
        "//  7 negative number pattern ({N}), 8 percent "
        "pattern,")
    lines.append(
        "//  9 negative percent pattern, 10 currency pattern "
        "({S}/{N}),")
    lines.append(
        "// 11 negative currency pattern, 12 month names long "
        "(standalone),")
    lines.append(
        "// 13 month names short (standalone), 14 month names "
        "long (in date),")
    lines.append(
        "// 15 month names short (in date), 16 weekday names "
        "long,")
    lines.append(
        "// 17 weekday names short, 18 weekday names narrow,")
    lines.append(
        "// 19 date pattern full, 20 long, 21 medium, 22 "
        "short,")
    lines.append(
        "// 23 time pattern short, 24 time pattern medium, "
        "25 day period by hour (24),")
    lines.append(
        "// 26 list patterns (two template, three template, "
        "sep),")
    lines.append(
        "// 27 relative-time patterns (7 units x past/future "
        "x 6 plural")
    lines.append(
        "//    categories, then yesterday/today/tomorrow/now),")
    lines.append(
        "// 28 compact patterns (powers 3..15 x divisor, "
        "prefix, suffix,")
    lines.append(
        "//    6 category suffix variants), 29 first day of "
        "week (1=Mon),")
    lines.append(
        "// 30 weekend days, 31 direction, 32 language name "
        "(own),")
    lines.append(
        "// 33 language name (English), 34 language name "
        "(Arabic),")
    lines.append(
        "// 35 plural categories, 36 numbering system, 37 "
        "resolved locale,")
    lines.append(
        "// 38 default calendar, 39 era name, 40 weekday "
        "names long (in date).")
    lines.append("")
    lines.append("fn locdata_version() -> String {")
    lines.append(f'    return "ICU {data["icu"]}";')
    lines.append("}")
    lines.append(
        f"fn locdata_locale_count() -> Int {{ return "
        f"{len(records)}; }}")
    lines.append("")
    lines.append("// All supported locale tags, sorted.")
    lines.append("fn locdata_locales() -> List<String> {")
    lines.append("    var out: List<String> = [];")
    for loc in LOCALES:
        lines.append(f"    out.push({yev_string(loc)});")
    lines.append("    return out;")
    lines.append("}")
    lines.append("")
    lines.append(
        "// The embedded record for exactly this tag, or \"\" "
        "when the")
    lines.append("// tag is not a supported locale.")
    lines.append(
        "fn locdata_record(tag: &String) -> String {")
    for loc, record in zip(LOCALES, records):
        lines.append(
            f"    if tag == {yev_string(loc)} {{")
        lines.append(f"        return {yev_string(record)};")
        lines.append("    }")
    lines.append('    return "";')
    lines.append("}")
    lines.append("")
    lines.append(
        "// Umm al-Qura calendar: epoch day of 1300-01-01 AH "
        "and the")
    lines.append(
        "// month lengths for 1300..1600 AH as one character "
        "per month")
    lines.append("// ('0' = 30 days, '9' = 29 days), from ICU "
        "islamic-umalqura.")
    lines.append("fn locdata_hijri_start_day() -> Int {")
    lines.append(f"    return {data['hijriStart']};")
    lines.append("}")
    lines.append("fn locdata_hijri_month_lengths() -> String {")
    lengths = data["monthLengths"]
    chunks = [lengths[i:i + 240]
              for i in range(0, len(lengths), 240)]
    lines.append(f"    var out = {yev_string(chunks[0])};")
    for chunk in chunks[1:]:
        lines.append(f"    out += {yev_string(chunk)};")
    lines.append("    return out;")
    lines.append("}")
    # Bidi classes for every assigned codepoint, from
    # Python unicodedata (DerivedBidiClass): ranges whose
    # class is not the default L, as a binary-search tree.
    # Class codes match LOC_BIDI_* in std/localization.yev:
    # L0 R1 AL2 EN3 AN4 ES5 ET6 CS7 NSM8 B9 S10 WS11 ON12
    # LRE13 RLE14 LRO15 RLO16 PDF17 LRI18 RLI19 FSI20 PDI21
    # BN22.
    import unicodedata
    class_code = {"R": 1, "AL": 2, "EN": 3, "AN": 4, "ES": 5,
                  "ET": 6, "CS": 7, "NSM": 8, "B": 9, "S": 10,
                  "WS": 11, "ON": 12, "LRE": 13, "RLE": 14,
                  "LRO": 15, "RLO": 16,
                  "PDF": 17, "LRI": 18, "RLI": 19, "FSI": 20,
                  "PDI": 21, "BN": 22}
    ranges = []
    start = prev = None
    prev_cp = 0
    for cp in range(0x110000):
        cls = unicodedata.bidirectional(chr(cp)) or "L"
        if cls != prev:
            if prev not in (None, "L"):
                ranges.append((start, prev_cp, class_code[prev]))
            start, prev = cp, cls
        prev_cp = cp
    if prev not in (None, "L"):
        ranges.append((start, prev_cp, class_code[prev]))
    lines.append("")
    lines.append(
        f"// Bidi class ranges (unicodedata "
        f"{unicodedata.unidata_version}, {len(ranges)} ranges; "
        "default L).")
    lines.append("fn locdata_bidi_class(cp: Int) -> Int {")

    def emit(lo, hi, depth):
        indent = "    " * (depth + 1)
        if lo >= hi:
            a, b, code = ranges[lo]
            lines.append(
                f"{indent}if cp >= {a} && cp <= {b} "
                f"{{ return {code}; }}")
            lines.append(f"{indent}return 0;")
            return
        mid = (lo + hi) // 2
        lines.append(
            f"{indent}if cp < {ranges[mid + 1][0]} {{")
        emit(lo, mid, depth + 1)
        lines.append(f"{indent}}}")
        emit(mid + 1, hi, depth)

    emit(0, len(ranges) - 1, 0)
    lines.append("}")
    out_path = ROOT / "std" / "locdata.yev"
    out_path.write_text("\n".join(lines) + "\n")
    print(f"wrote {out_path} ({len(records)} locales, "
          f"{out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
