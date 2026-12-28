# Closure batch 54 — language/library/engine quality + completeness

Ibrahim: improve the language itself, libraries and engines at
highest accuracy, complete anything missing without him having
to say. No app sent every minute; report causes/improvements.
4 parallel tracks from e1d6cc4, merged locally, no push.

## A Language/compiler (docs/closure54-a.md)
Impl owner type arguments were parsed and discarded
(`impl Tr for List<String>` applied to every List) — now
recorded and validated; formatter changed meaning
(`(a*b).abs()` -> `a*b.abs()`) — precedence fixed; lint
false positives/misses (method-only use, recursive-only,
match-arm vars, unreachable unions, discarded method Result);
diagnostics leaked `List$Int` encoding -> `List<Int>`.
check_closure54_a PASS (83 checks), 141 examples check.

## B Libraries (docs/closure54-b.md, 118 audited)
diff dropped final-newline fact; localization INT_MIN traps
in formatters/plurals and large-decimal toInt death; yaml
dump emitted `---`/`...` unquoted (no round-trip); toml 1.1
inline-table newlines/comments/trailing comma + `\xHH`
UTF-8 code point. check_closure54_b 0 failures.

## C Engines graphics/text/UI (docs/closure54-c.md)
Gradient circle AA, bitmap centre sampling, dirty bounds
stroke width, negative geometry mirroring, control/soft-
hyphen BN class, cluster/bidi fixes; MUI ancestor-disabled
gates everything, navigation keys typed glyphs, flex
largest-remainder, app-bar title ink; UI focus/activate
guards, dropdown options clickable/flip/highlight, grid
missing-id compaction, slider knob inset.
check_closure54_c 0 failures, mobile_ui_test 323/323.

## D Runtime/Android (docs/closure54-d.md)
Bridge thread stacksize failure ignored, permission
double-delivery race + result-code mapping, warm-intent URI
dropped, black buffer cleared starting marker; backup NUL
truncation via strlen, share/export failure honesty; Java
caps/close-outcome/A11yTree/provider guards; HardwareSessions
stale camera onOpened, biometric BUSY; mobile_tools
bluetooth permission set, SDK validation, zip traversal/
inflate cap, predictable tmp dir, hardening flags.
check_closure54_d 0 failures, host 109/109.

## Verification merged (sequential)
Fresh release yevc, cargo fmt --check clean, clippy
--all-targets -D warnings clean, cargo test --release
156/156, check_closure54_{a,b,c,d} 0 failures.
Phone proof of new paths pending Ibrahim's next app build;
host evidence only, no app sent.
