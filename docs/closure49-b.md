# Closure 49-b — std libraries completeness/correctness

Scope: every std unit except `gfx` / `mobile_ui` (116 of 118).
Method: static stub/TODO/decision-only scan over all 116, then
differential probes against Python oracles (fnmatch,
configparser, csv, urllib/ipaddress, decimal, json, tomllib,
re, hashlib, datetime, zipfile) and known vectors (RFC 3986
§5.4 resolution, RFC 5952, RFC 6455 frames, MQTT topic rules,
AES/ChaCha20-Poly1305/X25519/Ed25519/GCM vectors, Google
polyline/plus-code examples) over the pure libraries. Each
candidate defect was verified in code and by running it
before any fix. Additions only, no new units, no app, no push.

## Fixed (6 libraries)

1. **glob** — the GNU POSIX classes `[[:word:]]` /
   `[[:ascii:]]` and the negated form `[[:^digit:]]` were
   parsed as literal bracket members and never matched as
   classes. All three now work; the negated form is the
   complement ranges over 0..0x10FFFF, so it also composes
   inside a mixed class (`[a[:^digit:]]`). The other POSIX
   classes (alpha/digit/alnum/space/upper/lower/xdigit/
   punct/cntrl/print/graph/blank) already matched.
2. **ini** — a UTF-8 BOM (what Windows editors write) made
   `ini_parse`, `ini_parse_lenient` and the options parsers
   reject the whole file ("option outside any section").
   The BOM is stripped in both parser bodies, as `csv`
   already did. Everything else matched configparser
   defaults (case-sensitive sections, lower-cased keys,
   DEFAULT inheritance, `%(name)s` interpolation, duplicate
   errors, continuation lines, inline comments kept).
3. **validation** — `valid_slugify` dropped every accented
   letter: `"Café Über"` → `"caf-ber"`. Latin-1 / Latin
   Extended-A / Vietnamese letters now transliterate to
   their ASCII base (`"cafe-uber"`, `"strasse-aesop"`,
   Django slugify semantics) and combining marks drop
   without becoming separators (`"cafe\u{301}x"` → `"cafex"`).
   Scripts with no ASCII folding (Arabic, CJK) remain
   separators, as documented. UUID/semver/Luhn/IBAN/ISBN/
   EAN/phone/email/IPv4 checks all matched their standards;
   colour parsing stays hex-only by documented scope
   (`#RGB`/`#RRGGBB`/`#RRGGBBAA`, a pinned test rejects
   `#RGBA`).
4. **url** — `url_normalize` lowercased the host but left
   IPv6 literals uncompressed, so `[0:0:0:0:0:0:0:1]` and
   `[::1]` normalised differently and `url_equivalent`
   called the same host different. Hosts are now RFC 5952
   canonical: longest zero run of ≥2 compressed (first on a
   tie, single zero never), no leading zeros, lowercase,
   IPv4-mapped/compatible in mixed form
   (`::ffff:192.0.2.1`), zone id kept. RFC 3986 §5.4
   resolution examples otherwise matched; `//g` resolving
   to `http://g` (urllib) rather than the RFC table's
   `http://g/` is pinned by an existing test and was left.
5. **datetime** — `dt_parse_iso` rejected the ISO week date
   `"2024-W01-1"` (Python `fromisoformat` accepts it) and
   the ordinal date `"2024-060"`. Both parse now, including
   with a time/zone tail; week is checked against the ISO
   weeks in that year (2021-W53 rejected, 2020-W53-7 =
   2021-01-03) and ordinal against days in year. Weekday,
   ISO week, add-months/year clamping and offset handling
   already matched.
6. **markdown** — `md_slug` lowercased ASCII only, so
   `"Café Über"` anchored as `café-Über` with a capital Ü
   in the heading id. It now lowercases Latin-1 / Latin
   Extended-A / Greek / Cyrillic / Armenian / fullwidth
   codepoints (`café-über`, `αβγ-αλφα`, `привет-мир`;
   İ → i + combining dot, as JS/GitHub). Tables, task
   lists, fences, reference links, nested lists and raw
   HTML (CommonMark) already behaved.

## Audited, no defect found (documented semantics kept)

- **csv / encoding / hash / crypto** — quoting, BOM, NUL
  rejection, sniffing; base64/32/58/85, ascii85,
  quoted-printable, hex, form encoding (strict canonical
  padding rejected, by design); md5/sha1/sha2/sha3/shake/
  blake2 digests matched hashlib; AES-128/256, AES-GCM,
  ChaCha20-Poly1305, X25519 and Ed25519 matched the
  published vectors byte for byte.
- **json / toml / yaml / xml** — strictness matched their
  specs (duplicate JSON keys and lone surrogates rejected,
  JS-style number stringify documented; TOML dates/times/
  dotted keys/inline tables; YAML 1.2 core scalars, anchors,
  merge keys, block scalars, tricky-string dump round-trip
  exact; YAML/XML accept a BOM, TOML/JSON reject it like
  tomllib/json). Canonical JSON sorts keys bytewise as
  documented (not RFC 8785 number form).
- **decimal / math / collections / sort / random** —
  rounding modes, rem/mod/floor-div signs, sqrt/div
  precision matched Python decimal (no negative zero and
  no underscores are documented differences); gcd/lcm/
  comb/isqrt/floor-div, median/mode/average (saturating
  sums), float sort NaN placement, seeded RNG bounds,
  shuffle, UUIDv4 shape all behaved.
- **text / regex / diff** — graphemes (family/flag/
  combining = 1), Unicode upper/lower, title case,
  center/zfill/expand-tabs/dedent matched Python where
  claimed (empty-needle replace/split are documented
  copies); regex is a Thompson NFA — no lookahead/backrefs
  by design, `\b`/`(?m)`/`\z` work under its full-match
  `regex_match_str`, Unicode `\d`/`\w`/`\p{...}` matched;
  unified diff byte-matched difflib on unambiguous input.
- **http / websocket / mqtt / smtp / zip** — header
  combining, obs-fold unfolding, chunked + trailers,
  ranges, Accept q-values, ETag matching; RFC 6455 accept
  key and masked/fragmented frames; MQTT `+`/`#`/`$SYS`
  topic rules and remaining-length encoding; SMTP multiline
  replies and EHLO extensions; zip stored/deflated output
  read back by Python zipfile (small entries stored, by
  design; 65535-entry / 4 GiB limits are explicit).
- **geo / maps / localization / template / net_idna** —
  haversine/geohash/plus-code/polyline matched known
  values, point-in-polygon includes the boundary; CLDR
  Arabic/Russian/Polish/French plural categories, locale
  digits/grouping, currency exponents via the `_code`
  form, Hijri dates; Jinja-style escaping/filters/loop
  metadata; IDNA ß/uppercase/Arabic/emoji/underscore
  handling matched UTS #46 expectations.
- **Remaining units** (ai, android_*, animation, audio,
  biometric, bluetooth_nfc, camera, cloud, compiler_runtime,
  concurrent, contacts_calendar, contracts, core, data, db,
  debugger, device*, diff, dns*, files_share, game,
  generator, gpu, graphics3d, haptics, hardware_sessions,
  hot_reload, http2, https, io, kv, locdata, log, media*,
  ml, mobile, mqtt5, mqtt_broker, navigation,
  observability, photo, plugin, proptest, quic*, resource,
  secure_*, security, sensors, server, sort_parallel,
  sqlite_write, state, storage, supervision, test, testkit,
  text_unicode, time, tls, tzdata, ui, video, vision, x509):
  static scan found no stub bodies or TODO/FIXME; the
  decision-only parts are the device/platform seams already
  named in `docs/std-status.tsv` (hardware, hosting, macOS),
  not closable here. Their examples and doc pages exist
  (118/118, checked). This pass did not re-probe every
  protocol state machine in that list behaviourally.

## Honest limits

- slugify transliteration covers Latin scripts; Arabic/CJK
  titles still slug to their ASCII parts only.
- md_slug lowercase is simple case mapping for the scripts
  listed; Greek final sigma and other context rules are not
  applied (Σ → σ everywhere).
- IPv6 canonicalisation applies in `url_normalize` (and so
  `url_equivalent`); `url_parse`/`url_to_string` still
  round-trip the host as written, by design.

## Verify

`python3 scripts/check_closure49_b.py` (needs
`target/release/yevc`, `../yev/target/release/yevc`, or
`YEV_YEVC`-style PATH lookup): static checks plus a probe
program asserting the six fixes with exact output (28
lines). The six touched units' examples were also run, plus
the existing suites for the touched areas sequentially:
`tests/auto_std/02_url_glob.yev` 92/92,
`tests/auto2_std/01_ini.yev` 61/61,
`tests/deepen_std/04_datetime_random_regex.yev` 81/81,
`tests/deepen_std/06_validation_contracts_testkit.yev`
109/109. `tests/auto2_std/03_markdown.yev` is 61/62 both
before and after this pass (verified on clean 270e595): its
angle-destination expectation wants a literal space in the
href where the code emits `%20`, which is the CommonMark
behaviour — a stale test expectation, left untouched here.
