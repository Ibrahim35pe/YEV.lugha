# Deepen wave 10 — std remaining (track 5)

Units touched: `regex`, `dns`, `kv`, `sort`. The other audited
units (`concurrent`, `gfx`, `ui`, `websocket`, `zip`, `glob`,
`diff`, `smtp`, `mqtt`) were not touched in this track and
remain partial in the full-document sense; `gfx`/`ui` are
bounded by the missing window/input backend, the network
units by the missing UDP/timeout runtime primitives named
below.

Standard applied (Ibrahim, 2026-12-25): the FULL requirement
in both spec documents plus competitor parity — not a
self-declared subset. Each unit below enumerates document
requirements and competitor requirements as met or unmet.
Unmet items are split into **(a) closable here, not yet done**
and **(b) externally blocked** (runtime/language primitive or
platform that does not exist in this tree). No unit is
classified complete-in-full.

Verification: `scripts/check_deepen10_std.py` — 328 REF
comparisons against independent Python references (`re`,
`bisect`/`heapq`/`statistics`/`itertools`, a `dict` model,
`ipaddress`, hand-built DNS wire bytes), a real local
DNS-over-TCP peer (A answer, CNAME chase, NXDOMAIN, question
mismatch, id mismatch), and an outside-developer trial per
unit. Existing suites re-run: `cargo test` 78/78,
`check_deep`, `check_quality`, `check_auto`, `check_auto2`,
`check_engines5`/`check_engines6` (all-std coexistence, 80
modules), `tests/deepen_std` (551 checks). All passed.

## std/regex.yev — PARTIAL

Document requirements: regex is not named in either document;
it sits under `yev.text` (spec 20.2, text handling) and the
general requirement that library behaviour be explicit and
tested. Competitor target: Python `re`, Rust `regex`, Go
`regexp` (RE2).

Met now:

- Thompson NFA, linear-time matching, no catastrophic
  backtracking (verified on `(a+)+$`); leftmost-longest
  semantics declared, with the two divergences from Python
  leftmost-first asserted explicitly in the check.
- Capture groups with Pike-VM priority semantics, named
  groups `(?P<name>...)` and `(?<name>...)`, duplicate-name
  rejection, `regex_captures` / `regex_captures_at` /
  `regex_captures_from` / `regex_capture_strings`,
  `regex_group_count/name/index`. Group values match Python
  on all 37 compared cases.
- Replacement expansion `$0`/`$&`/`$1`–`$9`/`${name}`/`${12}`/
  `$$` in `regex_replace_all`/`regex_replace_first`
  (previously `$1` was literal — behaviour change, declared).
- Inline flags `(?i) (?s) (?m) (?x)`, scoped `(?i:...)`,
  negated `(?i-m:...)`, group-local flag scoping, comment
  groups `(?#...)`.
- Assertions `\b \B \A \z \Z`, multiline `^`/`$`, dotall `.`.
- Classes: nested union `[a-c[x-z]]`, intersection
  `[a-z&&[^e]]`, POSIX `[[:alpha:]]` and 13 more, `[\b]`
  backspace, `\xHH`/`\uHHHH`/`\UHHHHHHHH` escapes in and out
  of classes, `{,n}` repetition.
- Defects fixed: `a{2}{3}` was silently a literal pattern
  (now invalid); `[\d-z]` was silently `\d`+`-`+`z` (now
  invalid); quantifying a bare assertion (`^*`, `\b*`) is now
  invalid like Python/Rust.
- Search/find-all/split/count/replace/escape APIs (existing),
  empty-match handling matching Python `finditer`/`re.split`
  on compared cases.

Unmet (a) closable here, not yet done:

- Unicode semantics: matching is byte-based; `.` consumes
  one byte of a multi-byte character, `\d\w\s` and
  case-insensitivity are ASCII-only, classes cannot hold
  codepoints above 255. Python/Rust/Go default to Unicode.
  Closing this needs a codepoint-based simulation plus
  generated Unicode category tables.
- No leftmost-first (Perl-like) mode option; lazy quantifiers
  behave as greedy under longest-match semantics.
- `regex_split` does not include capture groups in the result
  (Python `re.split` does); no find-iterator API; no
  replacement-by-function; no multi-pattern set matching.
- Search is O(text² × states) (each start simulates
  separately); a single-pass Pike scan would fix it.
- POSIX submatch-longest capture semantics differ from the
  implemented priority-order captures on some ambiguous
  patterns (declared in the unit header).

Unmet (b) externally blocked / by design:

- Backreferences, lookaround, possessive quantifiers:
  excluded by design, matching RE2/Rust `regex`. Not a gap
  against that competitor set; a gap against Python `re`/PCRE.

## std/dns.yev — PARTIAL

Document requirements: `yev.net` (spec 20.7) types and
`resolveHost(name)`; Network Engine (spec ch. 17 table);
mobile 7.3 (timeouts, retry with backoff/jitter, TLS by
default for network requests). Competitor target: Go `net`
resolver, dnspython, Rust `trust-dns`/`hickory`.

Met now:

- Wire codec: query building (RD/CD flags, EDNS OPT with
  bufsize + DO bit via `dns_build_query_ex`), response
  parsing with compression, pointer-loop/range rejection,
  presentation-format label escaping (`\.` `\\` `\DDD`, like
  dnspython).
- Record types A, AAAA (RFC 5952 + dotted IPv4-mapped),
  CNAME, NS, PTR, MX, TXT, SOA, SRV, CAA, DS, DNSKEY, RRSIG,
  NSEC, SVCB/HTTPS, OPT/EDNS surfaced on `DnsMessage`
  (udp size, version, DO, extended rcode), AD/CD flags,
  question class. Unknown types return raw hex.
- Defects fixed: name wire-length off-by-one (a 256-byte wire
  name was accepted); RDATA names could overrun `rdlen` into
  the next record (now rejected); SRV target compression was
  accepted (RFC 2782 forbids it; now rejected); labels
  containing `.`/non-printables were returned raw and could
  masquerade as extra labels (now escaped); resolver accepted
  answers whose question did not echo the query (now
  rejected, verified against the local peer).
- Resolver over TCP with id + response + question validation,
  CNAME chasing (`dns_resolve_a_chase`, loop-safe),
  `dns_answers_of_type`, reverse-name builder, resolv.conf
  parsing (nameservers + search domains) and
  `dns_system_servers`, TTL answer cache with explicit time.

Unmet (a) closable here, not yet done:

- DNSSEC validation (DS/DNSKEY/RRSIG/NSEC parse, signatures
  are not verified; no chain of trust, no NSEC/NSEC3 denial
  proof). Large but closable in pure YEV.
- DoT (RFC 7858) and DoH (RFC 8484): the tree has TLS/HTTPS
  units, so these are closable, just not wired into `dns`.
- Retry with backoff/jitter and multiple-server failover
  (mobile 7.3); search-domain expansion in the resolver;
  query-id randomness is time-derived, not cryptographic.
- SVCB/HTTPS SvcParams are hex, not structured; NSEC type
  bitmap is hex; no `dns_build_response`/server side; no
  zone-transfer (AXFR) client; no EDNS options (ECS, NSID,
  padding) beyond DO/bufsize.

Unmet (b) externally blocked:

- UDP transport: the runtime has TCP syscalls only, no UDP.
  Classic DNS-over-UDP, TC-bit retry logic, and mDNS are
  blocked on a runtime primitive.
- Receive timeout / cancellation: `tcp_recv` blocks; there is
  no non-blocking or deadline primitive, so mobile 7.3
  timeouts cannot be honoured by this unit.
- System resolver integration beyond resolv.conf parsing
  (nsswitch, mDNSResponder, Android `DnsResolver`) is
  platform work.

## std/kv.yev — PARTIAL

Document requirements: `yev.storage`/`yev.db` (spec 20.11)
types `KeyValueStore`, `SecureStore`, `Cache`;
`preferences.get/set`, `cache.get/set(key,value,ttl)`;
Storage Engine (files, preferences, encrypted storage,
databases); mobile 7.1 (local database: transactions,
migrations, indexes, relations, size monitoring — that is
the `db` unit's scope, not `kv`) and 7.2 (separation of
ordinary settings, files, and secrets; secrets in platform
keystores, never in plain config). Competitor target:
Python `dict`/`dbm`, Go `bbolt`, Android
`SharedPreferences`, `functools.lru_cache`.

Met now:

- Append-only escaped `key=value` store: put/get/has/delete,
  keys/values/entries (first-seen order, latest value),
  sorted keys, prefix scan, count, batch append
  (`kv_put_many`), `kv_put_if_absent`, `kv_pop`, `kv_clear`,
  compaction (single pass; missing file is an error, not
  silently created), file-size reporting. Keys/values with
  `=`, newlines, NUL, Arabic text round-trip; verified
  against a Python `dict` model.
- Typed preferences: int/bool/float put/get with strict
  parsing (float round-trips exactly).
- `KvCache`: spec 20.11 `Cache` — in-memory LRU with
  per-entry TTL, explicit time, hit/miss/eviction stats.
- Defect fixed: `kv_increment` aborted the whole program on
  integer overflow (stored `INT_MAX` + 1, or a stored value
  outside the Int range). It now refuses and leaves the file
  untouched; `kv_increment_value` returns the new value.

Unmet (a) closable here, not yet done:

- Persistent TTL entries in the file store (TTL exists only
  in the in-memory cache); range/prefix entry iteration
  beyond key listing; value-size/key-size limits are
  undocumented and unenforced; no store statistics beyond
  count/bytes; no import/export (JSON) helper.
- `kv_entries`/`kv_keys` are O(n²) in distinct keys (linear
  dedup scan); a hash index would fix it.
- Batch append is one write but not atomic; a torn final
  line is ignored on read (declared).

Unmet (b) externally blocked:

- Crash-atomic compaction/delete: the runtime has no
  rename/fsync builtin, so rewrites are in-place and a crash
  mid-rewrite can lose the file. Blocked on runtime
  primitives.
- Inter-process locking / multi-writer safety: no locking
  primitive; single-writer only (declared).
- SecureStore (spec 20.11, mobile 7.2): secrets must go to
  platform keystores; `kv` is plaintext ordinary-settings
  storage and says so. Keystore adapters are platform work
  (see `secure_storage` unit).
- Transactions/migrations/indexes/relations (mobile 7.1)
  belong to the `db` engine, not this unit.

## std/sort.yev — PARTIAL

Document requirements: `yev.collections` (spec 20.3)
`sorted<T>(items, by: (T,T) -> Ordering)`, `distinct`,
`binarySearch(items: SortedList<T>, value) -> SearchResult`.
Competitor target: Python `sorted`/`bisect`/`heapq`, Rust
`slice::sort`/`binary_search`, Go `slices`.

Met now:

- Spec surface: generic `sort_by`/`sorted_by` with a
  comparator closure, `sort_binary_search_by` and typed
  `SortSearchResult` (found + insertion point, Rust style)
  for Int/String/Float, `sort_distinct_ints/strings`
  (first-seen order, distinct from the sorted `dedup_*`).
- Typed sorts: quicksort Int/String (existing), stable merge
  sorts Int/String/Float-total, descending variants, float
  sort with declared NaN-last policy, float total order
  (`-inf < … < -0.0 < +0.0 < … < inf < NaN`), bisect
  bounds and counts for Int/String/Float.
- Selection/statistics: kth-smallest (quickselect),
  smallest/largest-n, median; argsort Int/String/Float
  (stable); merge/intersection/union of sorted lists
  (Int and String); rotate; next/prev permutation;
  stable pairs-by-key and strings-by-length.
- Verified against Python `sorted`/`bisect`/`heapq`/
  `statistics`/`itertools` on empty, singleton, duplicate-
  heavy, reversed, sorted, and Int-extreme inputs.

Unmet (a) closable here, not yet done:

- Generic `sort_by` is stable insertion sort, O(n²); the
  typed sorts are O(n log n). A generic merge sort needs an
  auxiliary `List<T>` copy path the borrow checker accepts
  for all `T`, or a generic quicksort (unstable).
- No key-extraction sort (`sorted(key=...)` style) — the
  comparator form covers it, less ergonomically.
- String order is byte-wise UTF-8 (= codepoint order), not
  locale/Unicode collation; `sort_strings_by_length` counts
  bytes, not codepoints/graphemes.
- No parallel sort; no radix/counting sort for Int; argsort
  is O(n²) insertion on indices.
- `sort_floats` (NaN-last) is O(n²) insertion;
  `sort_floats_total` is the O(n log n) path.

Unmet (b) externally blocked:

- Float total order cannot distinguish `-NaN` from `+NaN`:
  YEV has no float bitcast, so NaN sign is unobservable from
  YEV code. All NaNs sort as `+NaN` (declared in the unit).

## Numbers

- `check_deepen10_std.py`: 328 REF comparisons, all passing
  (sort ~180, regex ~80, kv ~20, dns wire ~25, socket peer
  5, developer trials 4, plus in-program assertions).
- Changed: `std/regex.yev`, `std/dns.yev`, `std/kv.yev`,
  `std/sort.yev`, new `scripts/check_deepen10_std.py`, this
  file. No compiler/runtime changes; nothing pushed.
- Compatibility notes: `Regex` and `DnsMessage` structs
  gained fields (external struct literals need the new
  fields; none exist in this repo); regex replacement `$1`
  now expands groups instead of staying literal; DNS names
  with special bytes are now presentation-escaped;
  `kv_compact` on a missing file returns -1 instead of
  creating an empty file and returning 0.
