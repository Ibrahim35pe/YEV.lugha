# Closure68-b — std libraries quality

Units audited (none in the recent audit lists):
`generator`, `log`, `net_idna`, `testkit`, `mqtt`, `io`.
Oracles: Python `idna` (UTS #46), `math.isclose`,
`pathlib`, MQTT 3.1.1 §1.5.3/2.2.3/4.7. Every defect
below reproduced on base `281019c` (trap or wrong
value) before fixing. Additions only; still 118 units.

## Defects, causes, fixes

- **generator** — `gen_range` advanced with `i + step`
  unguarded, trapping on overflow after its last value
  near INT_MAX/INT_MIN (the async range already
  stopped). Now stops instead of overflowing.
- **log** — `log_replace_all` sliced one byte at a
  time, trapping on any Arabic/non-ASCII text even when
  the secret never occurred; now copies whole spans
  between matches. Level 999 was recorded and
  `enabled(999)` true; entries now require the six
  catalog levels.
- **net_idna** — valid A-labels (`xn--bcher-kva.ch`)
  failed `ni_to_ascii` on the positions 3–4 hyphen rule
  (runtime resolver accepts them); now validated by
  decode + exact re-encode. The claimed
  general-category gate did not exist: ☃, 😀, €, NBSP
  and leading combining marks validated; S*/Z*/P*
  (except CONTEXTJ middle dots) and leading marks now
  refused. UTS #46 ignored chars (soft hyphen etc.)
  were punycoded instead of mapping-removed. ZWJ/ZWNJ
  were blanket format errors, refusing valid Persian
  labels (می‌خواهم); now CONTEXTJ-style context is
  required. `ni_to_unicode` ignored
  `verify_dns_length`; the A-label form is now
  measured.
- **testkit** — `assert_near(inf, inf, 0)` failed
  (`inf - inf` is NaN; Python `math.isclose` holds);
  exact equality now passes, NaN still fails.
  `testkit_eventually(INT_MAX)` trapped computing the
  deadline; it saturates. Full-range
  `rng_range(INT_MIN, INT_MAX)` only returned
  `lo..lo+1_000_000`; now float-scales over the whole
  width (documented wide-path bias). Inclusive
  `hi = INT_MAX` never returned INT_MAX; now reachable
  (exact offset draw for positive `lo`).
- **mqtt** — string-field validation refused only NUL
  and BOM; control chars (U+0001–001F, U+007F–009F)
  and noncharacters (U+FDD0–FDEF, xFFFE/xFFFF) passed
  in topics/credentials (§1.5.3). Non-minimal
  remaining-length (PINGREQ as `C0 80 00`) decoded as
  valid. Forged QoS-3 / DUP-at-QoS-0 publishes parsed.
  Negative offsets trapped in
  `mqtt_decode_remaining_length`/`mqtt_read_u16`.
  Forged `next_packet_id = INT_MAX` trapped on
  allocate; ids normalise to 1..65535.
  `mqtt_parse_packet_id` accepted any 2-byte packet.
- **io** — `delete_recursive` guard was a 4-string
  denylist: `delete_recursive("sub/..")` emptied the
  working directory in a sandbox; `//`, `./`, `/.`
  also bypassed. Any all-separator path or final
  `.`/`..` component is now refused.
  `copy_directory` into itself recursed creating
  nested copies; textually inside/equal targets are
  refused and recursion depth is capped at 64
  (bounds symlink cycles). Forged `Bytes` elements
  (999) passed `bytes_get`/`bytes_slice`; both
  re-validate. `io_watch_parse` trapped on long digit
  runs and negative `pos`.

## Verification

`scripts/check_closure68_b.py` — 0 failures: static
markers, 118 units, Python oracles, and one compiled
probe per unit with exact expected output (Arabic
text, INT_MIN/INT_MAX edges, A-label round-trip,
sandboxed delete/copy guards with a surviving file).

## Remainders

- net_idna CONTEXTJ is an approximation (RTL letter or
  combining mark before, non-ASCII letter after), not
  the full RFC 5892 joining-type table; unassigned
  codepoints still unchecked (declared subset).
- testkit wide-range draws keep the documented slight
  bias; `mqtt_u16be` still truncates out-of-range
  values (low-level helper, callers validate).
- io copy depth cap 64 also bounds legitimate trees
  deeper than 64; textual inside-check cannot see
  symlink/relative aliases (depth cap bounds them).
  `bytes_concat`/`bytes_equal` propagate forged
  elements (no error channel; writers re-validate).
- generator enumerate/step-by counters overflow only
  after 2^63 items.
