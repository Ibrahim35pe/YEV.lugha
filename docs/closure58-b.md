# Closure 58-b — std libraries completeness/correctness

Scope: 7 libraries not covered by the batch 48–57
library tracks — `crypto`, `db`, `secure_storage`,
`security`, `storage`, `ui`, `device`. Method:
differential oracles (Python `hashlib`/`hmac`/
`pbkdf2_hmac` and MGF1, `sqlite3` LIKE and AVG,
bigint shifts), the units' own documented contracts,
Arabic/UTF-8 edge cases, overflow/INT_MIN,
invalid-input acceptance and round-trips. Every
defect below was verified by running it before
fixing. Additions only, no new units (still 118).

## Fixed (7 libraries)

1. **crypto** — `crypto_mgf1_hash` hung forever on an
   unknown `hash_id` (every digest empty, output never
   filled). HKDF-Expand (SHA-256 and SHA-384 forms)
   and PBKDF2 truncated out-of-range bytes through
   `byte_string`, so info `[256]` derived the same key
   as info `[0]`, against the header's "None on
   out-of-range bytes" promise. Bignum shifts of 16+
   bits produced unnormalised or negative limbs
   (`1 << 32` gave `[0, 65536]`, `1 << 63` a negative
   limb) instead of Python's bigint result; they now
   decompose into whole-limb plus within-limb shifts
   (a negative count clamps to 0 — the signature has
   no error channel). `crypto_bn_to_bytes_be` trapped
   on a negative length instead of returning `None`.
2. **db** — float/float comparison fell through to
   comparing `b.i` (0) against `a.f`, so `5.0 > 5.0`,
   `db_value_equals(5.0, 5.0)` was false, `WHERE
   price = 5.0` matched nothing and distinct values
   duplicated `5.0`. `db_value_to_string` trapped in
   `toInt` for magnitudes from ~9.2e12 to the old
   1e15 scientific threshold (now scientific beyond
   the largest value whose ×1e6 scaling fits an Int).
   `db_decode_float` accepted exponent 1200, decoding
   a finite encoding to infinity; the encoder writes
   `Finf` separately, so exponents past 1023 are
   refused. Arabic text round-trips through
   serialize/deserialize and int/float exact compare
   above 2^53 were already correct and are pinned.
3. **secure_storage** — clock arithmetic trapped at
   Int extremes: the idle check with `last_activity`
   INT_MIN vs `now` INT_MAX, the lockout deadline
   `now + delay` at INT_MAX, lockout-remaining and
   expiry/rotation windows across the full range.
   Comparisons and the deadline now saturate instead
   of forming unrepresentable differences.
   `sec_redact_log_line` covered only bare
   `name=value`, so `password: hunter2`,
   `password = hunter2`, the JSON form
   `"password":"hunter2"` and an Authorization
   bearer/basic credential rode through unredacted —
   the leak `docs/closure-logtest.md` named for this
   component's closure pass. All those forms redact
   now, preserving the line's own punctuation and
   value quotes; non-sensitive text (`time: 12:30`,
   `bearer of news`) passes through unchanged.
4. **security** — a hand-forged `Bytes` with
   out-of-range elements was truncated by
   `byte_string`: `hash([256])` equalled `hash([0])`
   and `hash([-1])` equalled `hash([255])`, against
   `std/io.yev`'s promise that a hand-mutated
   out-of-range element is a typed error, not a
   truncated byte. `hash`, `hmac`, `hkdf`, `pbkdf2`,
   `scrypt` and the password hashes (through
   `sec_hash_list`/`sec_hmac_list`), `shake128/256`,
   `argon2id`, ECDSA sign/verify and
   `secureStore_put` now refuse them with
   `InvalidInput`. SHA-256 of Arabic UTF-8 bytes
   matches `hashlib` and is pinned.
5. **storage** — LIKE `_` matched one *byte*, so one
   Arabic letter needed `__` and `_` matched half of
   it; SQLite's `_` matches one character. Pattern
   and text now decode to codepoints first (an
   invalid UTF-8 byte is one unit by itself,
   preserving the old byte behaviour on non-UTF-8
   text; ASCII case-insensitivity is unchanged, as
   SQLite's is). `AVG` of two INT_MAX values errored
   as integer overflow where SQLite returns the float
   `9.223372036854776e18`; AVG now widens to float on
   overflow, while `SUM` still errors exactly as
   SQLite's does. AVG counting a text cell as 0
   already matched SQLite and is unchanged.
6. **ui** — geometry trapped at Int extremes: a
   virtual list whose item heights sum past INT_MAX,
   `scroll_by`/`scroll_fraction`/`set_fraction` on a
   huge scrollable range, a slider tapped at
   `x = INT_MAX` (and a track a full INT_MAX wide),
   layout after an INT_MAX-wide widget, dropdown
   list height `count * h`, RTL mirroring and
   centring. Geometry arithmetic now saturates
   (`ui_sat_add/sub/mul`) and the slider clamps its
   offset to the track before scaling; ordinary
   geometry and Arabic wrap are unchanged and pinned.
7. **device** — per-mille memory/swap readings
   trapped when the meminfo parser saturated a huge
   total at INT_MAX (`used * 1000`); they scale both
   sides down first, as CPU usage already did.
   CPU-times total trapped summing two saturated
   fields (now saturates, busy clamped at 0). Disk
   percent trapped on `used=1` with INT_MAX available
   (`numer*10000 + denom - 1`); it divides first and
   rounds up on the remainder, and forged negative
   block counts no longer trap in `total - free` /
   `used + available`. Process `rss_kb` trapped
   multiplying saturated pages. A negative parse
   offset indexed before the string instead of
   reporting no digits. Battery capacity `"50abc"`
   and thermal `"45000abc"` were accepted as readings;
   the whole trimmed sysfs text must now be numeric.

## Audited, no defect found (documented semantics kept)

- **crypto** — Ed25519 verification already rejects
  small-order points and `S >= L`; X25519 rejects the
  all-zero shared secret; HKDF length bounds are the
  RFC 5869 `255 * HashLen` caps.
- **db** — `-inf` is not NaN here (`db_is_nan`'s extra
  clause is dead but harmless), NaN sorts after other
  numbers by design, and deserialize already refuses
  duplicate tables/columns, wrong row widths and bad
  escapes.
- **storage** — AVG/SUM over text cells and the
  memory driver's Bool-as-distinct-value semantics
  already match the documented SQLite divergences.
- **secure_storage** — `sec_expiring_within` counting
  already-expired secrets is kept; only its overflow
  was fixed.
- **Remaining units**: examples and doc pages exist
  for 118/118 (checked). This pass did not re-probe
  every protocol state machine behaviourally.

## Honest limits

- Saturation caps absurd geometry, clocks and totals
  at INT_MAX rather than reporting an exact
  unrepresentable value, matching batches 55–57.
- `crypto_bn_shl_bits`/`shr_bits` clamp a negative
  shift count to 0; the signatures have no error
  channel and internal callers pass 0..15.
- LIKE still has no `ESCAPE` clause in the SQL
  parser, so a literal `%`/`_` in a pattern cannot be
  escaped; that is a parser addition for a later
  pass, not a silent wrong answer in the matcher.
- The redaction safety net recognises the assignment
  and scheme forms above; it is not a log parser and
  a secret with no sensitive name near it still
  passes through, as before.

## Verify

`python3 scripts/check_closure58_b.py` (needs
`target/release/yevc`, `../yev/target/release/yevc`,
`YEV_YEVC`, or `yevc` on PATH): static checks,
Python-oracle values (`hashlib`/`hmac`/`pbkdf2_hmac`,
`sqlite3` LIKE/AVG/SUM, bigint shifts) and one probe
program per unit — the units' `sec_*` helper names
collide across secure_storage/security/storage, so
they cannot share a program — asserting each fix and
the Arabic behaviour found correct, exact output,
0 failures. The seven touched units' examples run
clean. `scripts/check_closure_storage.py` passes
(270 REF comparisons) and
`scripts/check_closure_security.py` passes (362 REF
comparisons). `scripts/check_closure_ui.py` fails on
`REF MISMATCH blend_multiply` identically on the
clean 9c79b0f tree (verified by stashing this
track's changes), so that mismatch is pre-existing
and unrelated. Existing `yevc` was used as-is; runs
were sequential.
