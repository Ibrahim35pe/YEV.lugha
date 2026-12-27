# Closure batch 25 track D — stage 10 regex tails

Base `484f556` (closure batch 24 merged), branch
`closure25-d`, worktree `~/workspace/yev-wt25d`.
Additions only, no new std units (118), no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Evidence: `scripts/check_closure25_d.py` — **70/70**
(curated mixed/POSIX/search cases, 300 randomised mixed
patterns against an exhaustive Python oracle, ~450
randomised POSIX patterns comparing the tag DFA against
the exhaustive walk, 756 single-pass search/captures/
find-all cases against the historical per-start
reference, 132 leftmost-first cases against Python
`re`, worst-case step bounds). Outside trial:
`examples/closure25_d.yev`. Regressions, sequential:
`check_closure11_stage1013.py` 123/123 (one expectation
updated: mixed `(?-u)` is now accepted, the remainder
this track closes), `check_closure_stage10.py` 60/60,
`check_closure20_c.py` 70/71 (the one failure is the
missing Studio binary in this worktree, unrelated;
its regex checks pass). `check_deepen11_regex.py` has a
pre-existing stale expectation (`(?i)ß` on `SS`, full
folding from closure18; verified identical on the base
tree), not a regression here. The two touched std units
were already not `yevc fmt`-clean before this track
(formatting them would rewrite ~1400 lines), so they
keep their existing style; the new example is formatted.
Counters: **118 std units, 5 complete in full here, 30
complete except device proof, chapters 0/31, no stage
closed** — stage 10's named closable-here remainders go
**3 → 0**; its excluded items (DNS GSS-API stack,
camera/location/haptics adapters + phone proof) remain,
so the stage itself is not closed.

## Remaining before → after

Before (audit `docs/closure24-stage-audit.md`, stage 10):
**3 closable here** — regex mixed byte/Unicode NFA,
regex POSIX tag DFA, regex worst-case search shape.
After: **0 closable here**; the three are closed below.
Nothing else in stage 10 was named closable, and no new
remainder is introduced (the honest limits under each
item are properties of the semantics, stated where they
apply, not unfinished surfaces).

### Mixed byte/Unicode NFA — closed

Before: `regex11_compile` refused any pattern mixing
byte and Unicode atoms ("mixed Unicode and (?-u) byte
atoms in one pattern are not supported"); a scoped
`(?-u:...)` had to wrap the whole pattern and `(?u)`
could not re-enable Unicode inside byte mode.

After: `regex_compile_mixed` / `regex_compile_mixed_options`
in `std/regex.yev` compile one NFA in which `(?-u)`
scopes (bare, to the end of the enclosing group, or
scoped `(?-u:...)`) are byte atoms — `.` one raw byte,
ASCII `\d\w\s\b` and UTS #18 `\b{...}` forms, 256-bit
byte classes with ranges/POSIX/nested/`&&`, raw-byte
literals — and `(?u)` switches back to codepoint atoms.
Groups, alternation, quantifiers, captures and flag
scoping are the shared parser machinery, so a capturing
group can span a mode switch. The pattern need not be
valid UTF-8 as a whole: raw bytes are legal inside byte
scopes, invalid UTF-8 in a Unicode atom/class is an
invalid pattern, and `\p{...}`/`\X`/`\u` in byte mode
are refused, never reinterpreted. `regex11_compile`
routes pure-byte patterns to the historical byte engine
and pure-Unicode patterns to the Unicode engine exactly
as before; only mixed patterns take the new route
(`Regex11.mixed`, `regex11_is_mixed`), with search,
captures and find-all trying every byte offset (a byte
atom can match inside a UTF-8 sequence). Plain
`regex_compile` keeps `(?-u)` as ASCII definitions over
codepoints, unchanged. Two deliberate differences from
the pure byte engine inside mixed scopes, matching the
Unicode side of the same pattern: `[]` is the empty
class and `[^]` any byte, nested classes and `&&`
intersection work, and `(?i)` folds a class before
negation. Byte-mode `$` keeps the byte engine's
before-final-newline meaning.

### POSIX tag DFA — closed

Before: `regex11_posix_captures` was an exhaustive NFA
walk over (state, position, captures), exponential in
pathological patterns, with a step budget making the
truncation explicit.

After: the default is a tag-DFA simulation
(`regex11_posix_tdfa_at_budget`, behind the existing
`regex11_posix_captures_at_budget` / `_at` /
`regex11_posix_captures` names): determinized simulation
bucketed by text position, keeping per NFA state the
Pareto frontier of tag-register (capture) vectors. A
vector is pruned only when another vector dominates it
for every group (participated beats unparticipated;
inside a group the earlier start wins; outside, longer
span then earlier start) — exact, because a dominated
thread following the identical future path can never
beat its dominator. Keeping only the single
lexicographically best vector per state would be
unsound (a later group entry can overwrite the group
that made a vector look best); the check script carries
counterexamples of that shape against the walk. Cost is
O(text × states × frontier × groups); the frontier is
one vector for unambiguous patterns. The exhaustive
walk remains as `regex11_posix_walk_at_budget`, an
oracle. The step budget still applies and `complete`
still goes false if it runs out, so a truncated answer
is never presented as proven POSIX. Leftmost search now
finds the start with the single-pass scan below.
`regex11_posix_captures_any_start` /
`regex11_posix_search_mixed` cover mixed patterns.
Pathological evidence: `((a|aa)+)+b` on 120 `a`s — tag
DFA complete in ~3.2k steps; the walk exhausts a 30k
budget (it needed 38k steps for 60 `a`s).

### Worst-case search shape — closed

Before: search simulated the NFA separately from every
candidate start, O(text² × states) worst case, in the
Unicode engine, the byte engine, captures and find-all.

After: `regex_leftmost_start_from` (and
`regex_bytes_leftmost_start_from`) find the leftmost
start in one left-to-right pass simulating all candidate
starts together — threads bucketed by reached position,
only the smallest start kept per state and position
(a larger start there has the identical future), injection
stopping once a match is recorded and only smaller starts
followed after that. The caller then runs the anchored
simulation at that one start, so spans and captures —
longest or leftmost-first, priority order, `\X` layering,
empty-match advancement — are exactly the historical
per-start search's, verified case-by-case against an
in-probe per-start reference. `regex_search`,
`regex_search_from`, `regex_captures_from`,
`regex_find_all` and the byte-engine equivalents all go
through it; `regex_search_any_start` /
`regex_captures_any_start` / `regex_find_all_any_start`
try every byte offset for mixed patterns. Cost per
search is O(text × states) thread steps plus O(text)
bucket memory. Evidence: `a+b` on 5000 `a`s + `c` (no
match) takes 25,004 scan steps where the per-start
shape simulates from ~5000 starts (~12.5M start-steps);
`(a|aa)+b` on 2000 `a`s + `c` takes 24,012. Find-all is
a sequence of such searches, so a pathological
longest-tail pattern can still rescan per match — that
is the longest-match semantics, not the search shape,
and each individual search is linear.
