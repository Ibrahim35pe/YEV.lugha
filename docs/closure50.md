# Closure batch 50 — language/library/engine quality + completeness

Ibrahim: improve the language itself, libraries and engines at
highest accuracy, complete anything missing without him having
to say. No app sent every minute; report causes/improvements.
4 parallel tracks from 2e0812f, merged locally, no push.

## A Language/compiler (docs/closure50-a.md)
Wide numerics Int128/UInt128/Float16: checked narrowing
conversions (was silent wrap), toFloat magnitude+sign,
wrapping/saturating/checked/abs/min/max methods, Float16
assoc consts, 128-bit match patterns + exhaustiveness,
for ranges, @derive on wide fields, registry collisions,
--opt wide-subtraction miscompile, f-string brace holes.
check_closure50_a 266 PASS. Self-host parity remainder named.

## B Libraries (docs/closure50-b.md, 118 audited)
observability future-version traceparent, animation CSS
linear() sharp jumps, resource magic detection
(FLAC/BMP/TIFF/ICO/AVIF/HEIC/MP4/ZIP/gzip/SVG/MP3),
audio WAV G.711 mu/A-law + float64 + fmt-after-data,
vision PNM maxval rejection, ai UTF-8-safe chunking +
codepoint token estimate. Oracle-verified.
check_closure50_b 0 failures.

## C Engines graphics/text/UI (docs/closure50-c.md)
AA arc/pie/path/thick-line/ellipse, single-blend alpha,
context clip, adaptive flattening, bitmap scaling,
gradient pixel-centre, bidi LRM/RLM/ALM/W7, wrap/clusters,
font 680→1477 glyphs, synthetic bold; MUI dp seams,
group opacity, font weight, progress/slider clipping,
AA charts/icons, RTL mirroring. check_closure50_c
0 failures, mobile_ui_test 323/323.

## D Runtime/Android (docs/closure50-d.md)
Sensor stop ownership (no main-thread join/double-join),
mutex released around ANativeWindow_lock, bounded
input/sensor drains, secure backup mutex, packed-pixel
fill, pushOsSettings IPC cache, mobile_tools symlink
cycle guard. check_closure50_d 0 failures, host 108/108.

## Verification merged (sequential)
See commit message / final report. Phone proof of new
rendering/input/lifecycle paths pending Ibrahim's next
app build; host evidence only, no app sent.
