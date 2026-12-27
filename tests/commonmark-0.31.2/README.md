# CommonMark 0.31.2 official example suite

`spec.json` is the unmodified official CommonMark
0.31.2 example suite (652 examples), obtained
2026-12-27 from https://spec.commonmark.org/0.31.2/spec.json
(specification: https://spec.commonmark.org/0.31.2/,
upstream: https://github.com/commonmark/commonmark-spec).

The examples are derived from the CommonMark
specification, Copyright (C) 2014-16 John MacFarlane,
released under Creative Commons Attribution-ShareAlike
4.0 (CC-BY-SA 4.0):
https://creativecommons.org/licenses/by-sa/4.0/

Run against `std/markdown.yev` by
`scripts/check_closure28_a.py`: 651/652 examples pass
exactly (heading `id` attributes normalized away); the
sole difference is example 611, where YEV's documented
GFM bare-autolink extension linkifies a bare URL that
plain CommonMark leaves as text.
