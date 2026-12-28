# Closure batch 52 — language/library/engine quality + completeness

Ibrahim: improve the language itself, libraries and engines at
highest accuracy, complete anything missing without him having
to say. No app sent every minute; report causes/improvements.
4 parallel tracks from 754d670, merged locally, no push.

## A Language/compiler (docs/closure52-a.md)
Const aggregate mutation silently lost -> E104; mutating a
collection while iterating it (infinite loop / skipped
elements) -> E202; trailing if/else-if/if-let is block value
like match; duplicate loop borrow diagnostics deduped.
check_closure52_a PASS (52 checks).

## B Libraries (docs/closure52-b.md, 118 audited)
server full IANA status table (503 no longer "Status");
random/testkit/proptest alphabet picks whole UTF-8 characters
(Arabic alphabets were invalid UTF-8) + char-based shrink;
graphics3d/ml float exponent capped (1e999999999 hung),
exact chunk scaling. check_closure52_b 0 failures.

## C Engines graphics/text/UI (docs/closure52-c.md)
Strict UTF-8 decode (overlong/surrogate rejected), path
implicit subpath starts, path length milli-pixel exact,
gradient hard-stop later colour; MUI reconcile spurious
MOVEs, validator codepoints, email/date/fit-tail/pager/wheel;
UI wrap cluster-safe (Arabic marks), trailing newline.
check_closure52_c 0 failures, mobile_ui_test 323/323.

## D Runtime/Android (docs/closure52-d.md)
Spawn stack leak (3000 spawn/join VmSize 5.5GB -> 4.3MB) +
guard page; crash-handler cross-thread atomic claim, sensor
alt stack, unbounded deep-link/px_to_dp/string caps, locked
pending slots; Java export truncation, pre-copy caps,
launcher guards; HardwareSessions generation guards.
check_closure52_d 0 failures, host 108/108.

## Verification merged (sequential)
Fresh release yevc, cargo fmt --check clean, clippy
--all-targets -D warnings clean, cargo test --release
154/154, check_closure52_{a,b,c,d} 0 failures.
Phone proof of new paths pending Ibrahim's next app build;
host evidence only, no app sent.
