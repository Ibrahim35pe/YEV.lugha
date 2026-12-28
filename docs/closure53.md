# Closure batch 53 — language/library/engine quality + completeness

Ibrahim: improve the language itself, libraries and engines at
highest accuracy, complete anything missing without him having
to say. No app sent every minute; report causes/improvements.
4 parallel tracks from 6293eb3, merged locally, no push.

## A Language/compiler (docs/closure53-a.md)
Mutating a temporary silently lost -> E104; nested block
comments (lexer/f-string/fmt/LSP); lint unreachable arms, pure
statements, discarded Result; formatter postfix parentheses.
check_closure53_a PASS (59 checks), 141 examples check.

## B Libraries (docs/closure53-b.md, 118 audited)
geo exponent hang capped exact scaling; regex_bytes
[[:ascii:]]; bluetooth_nfc NDEF ID order + TNF shape rules;
video ISO-8601 date durations, HLS date/target/version/BOM,
cue chars-per-second characters not bytes.
check_closure53_b 0 failures.

## C Engines graphics/text/UI (docs/closure53-c.md)
Radial shader was linear, pixel-centre sampling, rotated clip
four corners, save/restore paint, drawText alpha/scale, wrap
trailing line, Greek/Cyrillic composition, PPM strict;
MUI flex freeze/redistribute, 0 grid track, controller tabs,
validation/gesture/canvas/chart accuracy; UI switch/radio/
dropdown interactive, labels/AA/disabled, cluster backspace.
check_closure53_c 0 failures, mobile_ui_test 323/323.

## D Runtime/Android (docs/closure53-d.md)
Window/input-queue exactly-once release/detach; permission
atomics, secure-backup directory fsync, plaintext wipe,
restore fail-closed; input empty-motion/key-repeat; AArch64
spawn stacksize failure; SAF/share/a11y-cache, A11yTree
dup/cycle/clamp, provider projection/NUL names,
HardwareSessions stale-callback/session guards.
check_closure53_d 0 failures, host 108/108.

## Verification merged (sequential)
Fresh release yevc, cargo fmt --check clean, clippy
--all-targets -D warnings clean, cargo test --release
154/154, check_closure53_{a,b,c,d} 0 failures.
Phone proof of new paths pending Ibrahim's next app build;
host evidence only, no app sent.
