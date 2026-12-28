# Closure batch 51 — language/library/engine quality + completeness

Ibrahim: improve the language itself, libraries and engines at
highest accuracy, complete anything missing without him having
to say. No app sent every minute; report causes/improvements.
4 parallel tracks from 7556928, merged locally, no push.

## A Language/compiler (docs/closure51-a.md)
Generic closer merged with `=` parse (`List<Int>=`, `>>=`),
jointly-exhaustive product matches rejected E103 (Maranget
usefulness check), `--opt` erased `MIN % -1` trap.
check_closure51_a 37 PASS.

## B Libraries (docs/closure51-b.md, 118 audited)
websocket reserved close codes/non-UTF-8 reason, zip Windows
absolute/device names, http SameSite=None needs Secure, smtp
quoted-string/address-literal mailboxes, json RFC 8785 JCS.
check_closure51_b 0 failures.

## C Engines graphics/text/UI (docs/closure51-c.md)
Bidi script classes (Georgian/Hindi/Thai/CJK etc. reversed in
Arabic), combining-mark NSM/zero advance/clusters, tab stops,
exact frame timing; flex/grid largest-remainder, fling tail,
pinch CORDIC atan2, editor cluster steps; UI ancestor
hidden/disabled state, slider rounding.
check_closure51_c 0 failures, mobile_ui_test 323/323.

## D Runtime/Android (docs/closure51-d.md)
Main-thread ANR window lock on rotation, input mutex across
JNI IPC, sensors dead forever, JNI string cap before strdup,
stale-activity callbacks, crash-handler chain leak, forged
intent extras, camera/audio session races.
check_closure51_d 0 failures, host 108/108.

## Verification merged (sequential)
Fresh release yevc, cargo fmt --check clean, clippy
--all-targets -D warnings clean, cargo test --release
154/154, check_closure51_{a,b,c,d} 0 failures.
Phone proof of new paths pending Ibrahim's next app build;
host evidence only, no app sent.
