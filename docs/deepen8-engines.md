# Deepen wave 8 (engines track): device / cloud / mobile

Standard (Ibrahim): real completeness over breadth — finish
components to declared criteria, honest classification, nothing
for show. Three engines chosen from media/mobile/mobile_ui/
device/cloud because their remaining gaps were the most closable
in pure YEV here: media (5713 lines) and mobile_ui (5255) are
already deep; device (469) and cloud (715) were thin, and
mobile (2631) had named policy gaps around its existing core.
Additions only; existing APIs preserved except the documented
defect fixes. No new std units (80 total).

## Declared criteria (spec + competitor parity)

- **Device** (§18 Device, §20.14 `yev.device`; parity bar:
  Rust `sysinfo` / Go `gopsutil` / Python `psutil`, scoped to
  what Linux exposes without privileges): CPU count/model/
  frequency, per-CPU and aggregate CPU times with a correct
  usage-between-snapshots calculation, memory + swap, load,
  uptime, boot time, processes, hostname/kernel/OS/arch,
  battery, thermal, network interface counters, own-process
  RSS/threads. Unknown is `-1`/`""`/`present=false`, never a
  fabricated zero. Parsers take file content so they are
  fixture-testable; live wrappers read real `/proc`/`/sys`.
- **Cloud** (§18 Cloud, §20.17; parity bar: reqwest/boto3-lite
  client behaviour): URL parsing per RFC 3986 (case-insensitive
  scheme, IPv6 literals, no userinfo, fragment never sent),
  custom headers with reserved-header protection, explicit
  Content-Type, response headers, same-host redirects with
  RFC 9110 method rewriting (301/302/303 vs 307/308),
  Retry-After honoured, bounded retries/backoff, query
  build/parse, Link-header pagination, flat-JSON field access,
  HMAC signing with a freshness/replay window. Plain HTTP only
  (https refused explicitly, never downgraded; `std/tls.yev`
  exists separately and is not wired into this client).
- **Mobile** (Mobile Extensions 0.1 core; parity bar:
  Flutter/React-Native platform-model expectations + WorkManager
  + semver.org): strict semver parsing and full prerelease
  precedence, percent codec with decode-before-validate deep
  links (encoded traversal/secret keys refused) plus a link
  builder that round-trips, notification quiet hours with
  urgent/validation ordering, WorkManager-style unique
  background work (KEEP/REPLACE), a permission ask decision for
  UI flow, and offline-sync snapshot/restore so the queue
  survives process death (checksum-verified, running ops resume
  as pending under their idempotency keys).

## Defects found by probing, then fixed (verified before fixing)

- Device: `device_format_bytes(1048575)` printed `1024.0 KiB`
  (rounding never promoted a unit); 1 TiB printed `1024.0 GiB`.
- Cloud: three overflow **panics** (exit 101) on caller/server
  controlled input — chunked size with many hex digits,
  `cloud_backoff_ms` with a huge attempt, `cloud_part_count`
  near i64 max. URL parser accepted userinfo
  (`http://user@example.com` → host `user@example.com`) and
  spaces in hosts, rejected uppercase schemes, kept `#fragment`
  in the path, and returned IPv6 hosts bracketed (unusable for
  connect). `cloud_should_retry(600)` was true;
  `cloud_response_status("GARBAGE 200 OK")` returned 200.
- Mobile: semver prerelease precedence ignored
  (`1.0.0-alpha == 1.0.0`), leading zeros and empty prerelease
  accepted (`01.02.003`, `1.2.3-`). Deep-link router did not
  percent-decode, so `%2e%2e` traversal and `%74oken=` secret
  query keys were not recognised as such; scheme/host matching
  was case-sensitive. TEXT route params rejected decoded
  spaces, making encoded text params un-round-trippable.

## What was added

- `std/device.yev` 469 → 829 lines: swap totals/used, mem used,
  `DeviceCpuTimes` + parser (guest time excluded from total —
  the kernel already counts it in user/nice) +
  `device_cpu_usage_per_mille`, boot time, arch, CPU frequency,
  `DeviceBattery` (type/capacity/status; a VM without battery
  says so), thermal milli-°C, net interface list + counters,
  self RSS/threads, pure content parsers for all of it.
- `std/cloud.yev` 715 → 1542 lines: URL rewrite, overflow and
  status fixes, `CloudHeader`/`CloudFullResponse`,
  `cloud_request_full` (headers, content type, response
  headers, Retry-After capped at 5 s sleep, same-host redirects
  ≤10 with method rewriting, cross-host refused so credentials
  cannot leak), `cloud_post_json`, query build/parse/get,
  `cloud_link_next`, JSON escape/string/int field access
  (exact-key, escapes, `\uXXXX`→UTF-8), status classifiers,
  `cloud_signature_fresh_valid`.
- `std/mobile.yev` 2631 → 3189 lines: `MobSemver` strict parse
  + precedence (existing `mob_version_*` delegate), percent
  encode/decode + `mob_link_build`, router decode-before-
  validate + case-insensitive scheme/host, quiet hours
  (active/remaining/decision), `mob_bg_schedule_unique`,
  `mob_perm_ask_decision`, `mob_sync_snapshot`/`mob_sync_restore`
  (percent-escaped line format, checksum, whole-refusal on
  tampering, next-id continuity).

## Verification

`scripts/check_deepen8_engines.py`: builds the compiler, runs a
YEV program with **147 checks** (fixtures with hand-computed
values, live `/proc` readings, a real local HTTP server for
echo/headers/303/307/cross-host/429+Retry-After/Link/404, the
semver.org §11 precedence chain pairwise, sync snapshot
round-trip + tamper refusal, and an outside-developer trial
flow), plus **5 Python reference verifications** (HMAC vs
`hashlib`, query encoding vs `urllib.parse.quote`, arch/CPU
count vs the host, Retry-After elapsed ≥900 ms for a 1 s ask;
measured 1001 ms). Result: `CHECK DEEPEN8 ENGINES PASSED`.

Regression: `check_mobile.py` PASSED (mobile + mobile_ui +
reference + tools e2e), `check_engines.py` PASSED (1295 checks,
80-module coexistence), `tests/deepen_eng`, `tests/deepen_pkg`,
`tests/engines2` (incl. cloud_test, device_test) all PASSED.
`check_deepen.py` fails in `tests/deepen_lang`
(`contract_trait_impl` unexpectedly accepted) — reproduced
identically on the pristine tree; pre-existing, unrelated to
this track (compiler/contracts untouched).

## Honest classification

All three remain **partial** in the two documents' full sense
(0/31 chapters, 0 engines complete — unchanged):

- Device: complete for unprivileged Linux host information as
  declared above; still no sensors beyond battery/thermal
  sysfs, no display/input devices, no disk usage (no statvfs
  builtin), no non-Linux backend, battery only probes
  BAT0–BAT2 (no directory listing builtin).
- Cloud: complete for the declared plain-HTTP client criteria;
  no TLS in this client, no socket timeout (a peer that accepts
  and never answers can block), no connection pooling/keep-alive,
  no SigV4, JSON access is flat-object only, Retry-After
  HTTP-date form not parsed (falls back to backoff).
- Mobile: the decision/model layer is complete to the declared
  criteria; still no Android/iOS adapter, OS prompts, real
  background execution or push delivery — by design those are
  explicit adapter inputs, and the engine never promises what
  only the OS can grant.
