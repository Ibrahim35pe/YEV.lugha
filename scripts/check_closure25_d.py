#!/usr/bin/env python3
"""Closure batch 25 track D checks: stage 10 regex tails.

- Mixed byte/Unicode NFA: curated cases, plus randomised
  mixed patterns against an exhaustive Python oracle
  (leftmost start over every byte offset, longest end).
- POSIX tag DFA: curated submatch-longest cases, plus
  randomised patterns comparing the tag DFA against the
  exhaustive walk it replaced, and pathological cases
  where the walk exhausts its budget and the DFA does not.
- Worst-case search shape: single-pass search/captures/
  find-all compared against the historical per-start
  reference (in-probe) over diverse patterns, leftmost-
  first spans/captures against Python `re`, and step-count
  bounds on adversarial no-match texts (the old shape was
  O(text^2 x states); the scan is O(text x states)).

No new std units; blocked tracks untouched. Sequential;
scratch under a temp dir.
"""
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.environ.get("YEVC", os.path.join(ROOT, "target", "release", "yevc"))
if not os.path.exists(YEVC):
    YEVC = os.path.expanduser("~/workspace/yev/target/release/yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.expanduser("~/workspace/yev/target/debug/yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def run_probe(td, name, body):
    path = os.path.join(td, name)
    src = f'import "{ROOT}/std/regex_closure11.yev";\n' + HELPERS + body
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path], capture_output=True,
                       text=True, timeout=600)
    if r.returncode != 0:
        raise AssertionError(f"{name} rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    out = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def bs(data):
    """YEV byte-list literal for a bytes object."""
    return "[" + ",".join(str(b) for b in data) + "]"


HELPERS = r"""
fn bs(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        out += byte_string(xs[i]);
        i = i + 1;
    }
    return out;
}
fn enc_span(span: (Int, Int)) -> String {
    return to_string(span.0) + "," + to_string(span.1);
}
fn enc_caps(caps: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < caps.len() {
        if i > 0 {
            out += ",";
        }
        out += to_string(caps[i]);
        i = i + 1;
    }
    return out;
}
fn enc_opt_span(span: Option<(Int, Int)>) -> String {
    return match span {
        Some(s) => enc_span(s),
        None => "none"
    };
}
fn enc_opt_caps(caps: Option<List<Int>>) -> String {
    return match caps {
        Some(c) => enc_caps(&c),
        None => "none"
    };
}
"""


def curated(td):
    # (label, pattern bytes, text bytes, expected span or None)
    mixed = [
        ("uni-byte-uni", "é(?-u:.)é".encode(), "xé".encode() + b"\xff" + "éy".encode(), (1, 6)),
        ("inside-utf8", rb"(?-u:\xA9)b", "©b".encode(), (1, 3)),
        ("byte-class-run", "a(?-u:[0-9]+)é".encode(), b"xa123" + "é".encode(), (1, 7)),
        ("byte-perl", r"(?-u:\d+)é".encode(), b"42" + "é".encode(), (0, 4)),
        ("byte-word-not-uni", r"(?-u:\w)".encode(), "é".encode(), None),
        ("uni-word", r"\w".encode(), "é".encode(), (0, 2)),
        ("byte-boundary", r"é(?-u:\b)foo".encode(), "éfoo".encode(), (0, 5)),
        ("byte-dollar", r"a(?-u:$)".encode(), b"a\n", (0, 1)),
        ("uni-dollar", rb"a$", b"a\n", None),
        ("empty-byte-class", "é(?-u:[]a)".encode(), "éa".encode(), None),
        ("empty-byte-class-alt", "é(?-u:[]|a)".encode(), "éa".encode(), (0, 3)),
        ("any-byte-class", "é(?-u:[^])".encode(), "é".encode() + b"\xff", (0, 3)),
        ("byte-intersect", "é(?-u:[\\x00-\\xff&&[^\\n]])".encode(), "é".encode() + b"\xff", (0, 3)),
        ("byte-intersect-nl", "é(?-u:[\\x00-\\xff&&[^\\n]])".encode(), "é".encode() + b"\n", None),
        ("byte-nested", "é(?-u:[[0-9][a-f]]+)".encode(), "é9f".encode(), (0, 4)),
        ("ci-byte-negclass", "é(?i)(?-u:[^a])".encode(), "éA".encode(), None),
        ("ci-byte-negclass-b", "é(?i)(?-u:[^a])".encode(), "éb".encode(), (0, 3)),
        ("raw-byte-literal", b"a(?-u:\xff)b", b"a\xffb", (0, 3)),
        ("alt-across-modes", "(é|(?-u:\\xff))".encode(), b"\xff", (0, 1)),
        ("alt-across-modes-uni", "(é|(?-u:\\xff))".encode(), "é".encode(), (0, 2)),
        ("ci-scoped", rb"(?i:a(?-u:b)c)", b"AbC", (0, 3)),
        ("byte-repeat", "é(?-u:.{2,3})é".encode(),
         "é".encode() + b"\x00\x01" + "é".encode(), (0, 6)),
        ("bare-switch", rb"a(?-u:.)(?u)b", b"a\x00b", (0, 3)),
        ("reenable", rb"(?-u)a.(?u)" + "é".encode(), b"a\xff" + "é".encode(), (0, 4)),
        ("scoped-not-wrapping", rb"(?-u:ab)c", b"abc", (0, 3)),
        ("kelvin-uni-ci", "(?i)k".encode(), "K".encode(), (0, 3)),
        ("kelvin-byte-ci", rb"(?i)(?-u:k)", "K".encode(), None),
    ]
    lines = []
    for label, pat, text, _ in mixed:
        lines.append(
            f'println("{label}=" + enc_span(regex11_search('
            f'&regex11_compile(&bs(&{bs(pat)})), &bs(&{bs(text)}))));')
        lines.append(
            f'println("{label}-mixed=" + to_string('
            f'regex11_compile(&bs(&{bs(pat)})).mixed));')
    # captures spanning a switch; group spanning iterations
    lines.append(
        'println("caps-switch=" + enc_opt_caps(regex11_captures('
        '&regex11_compile(&bs(&' + bs(rb"(a(?-u:.)(?u)b)") + ')), &bs(&'
        + bs(b"a\x00b") + "))));")
    lines.append(
        'println("caps-iter=" + enc_opt_caps(regex11_captures('
        '&regex11_compile(&bs(&' + bs("((?-u:.)é)+".encode()) + ')), &bs(&'
        + bs(b"\xff" + "é".encode() + b"\x00" + "é".encode()) + "))));")
    lines.append(
        'println("findall-mixed=" + enc_caps(&regex11_find_all('
        '&regex11_compile(&bs(&' + bs("(?-u:.)é".encode()) + ')), &bs(&'
        + bs(b"\xff" + "é".encode() + b"\xfe" + "é".encode()) + "))));")
    # invalid mixed patterns refused; pure routes unchanged
    for label, pat in [
            ("bad-byte-prop", rb"a(?-u:\pL)"),
            ("bad-byte-grapheme", rb"a(?-u:\X)"),
            ("bad-byte-unicode-esc", rb"a(?-u:\u0041)"),
            ("bad-raw-uni", b"(?-u:.)\xff"),
            ("bad-unterminated", rb"a(?-u:[0-9)")]:
        lines.append(
            f'println("{label}=" + to_string('
            f'regex11_compile(&bs(&{bs(pat)})).ok));')
    lines.append(
        'println("pure-byte=" + to_string(regex11_compile('
        '&bs(&' + bs(rb"(?-u)a.c") + ')).byte_mode));')
    lines.append(
        'println("pure-byte-span=" + enc_span(regex11_search('
        '&regex11_compile(&bs(&' + bs(rb"(?-u)a.c") + ')), &bs(&'
        + bs(b"a\xffc") + "))));")
    lines.append(
        'println("pure-uni-mixed=" + to_string(regex11_compile('
        '&bs(&' + bs("é+".encode()) + ')).mixed));')
    # (?-u) in plain regex_compile is still ASCII-over-codepoints:
    # '.' matches the whole é; mixed byte dot matches one byte.
    lines.append(
        'match regex_compile(&"(?-u).") { Some(re) => { '
        'println("plain-byteu=" + enc_opt_span(regex_search(&re, &"é"))); }, '
        'None => { println("plain-byteu=bad"); } };')
    lines.append(
        'match regex_compile_mixed(&"(?-u).") { Some(re) => { '
        'println("mixed-byteu=" + enc_opt_span('
        'regex_search_any_start(&re, &"é"))); }, '
        'None => { println("mixed-byteu=bad"); } };')
    body = "fn main() -> Int {\n" + "\n".join(lines) + "\nreturn 0;\n}\n"
    out = run_probe(td, "curated.yev", body)
    for label, pat, text, expected in mixed:
        want = "none" if expected is None else f"{expected[0]},{expected[1]}"
        got = out[label]
        if expected is None:
            got = "none" if got == "-1,-1" else got
        check(got == want, f"mixed {label}", f"want {want} got {got}")
    # patterns with a byte switch that are not pure-byte are mixed
    for label in ["uni-byte-uni", "inside-utf8", "bare-switch",
                  "reenable", "scoped-not-wrapping"]:
        check(out[label + "-mixed"] == "true", f"{label} routed mixed")
    check(out["caps-switch"] == "0,3,0,3", "captures span switch",
          out["caps-switch"])
    check(out["caps-iter"] == "0,6,3,6", "group spans mode iterations",
          out["caps-iter"])
    check(out["findall-mixed"] == "0,3,3,6", "mixed find_all",
          out["findall-mixed"])
    for label in ["bad-byte-prop", "bad-byte-grapheme",
                  "bad-byte-unicode-esc", "bad-raw-uni",
                  "bad-unterminated"]:
        check(out[label] == "false", f"{label} refused")
    check(out["pure-byte"] == "true", "pure byte route kept")
    check(out["pure-byte-span"] == "0,3", "pure byte span")
    check(out["pure-uni-mixed"] == "false", "pure unicode route kept")
    check(out["plain-byteu"] == "0,2", "regex_compile (?-u) unchanged",
          out["plain-byteu"])
    check(out["mixed-byteu"] == "0,1", "mixed (?-u). is one byte",
          out["mixed-byteu"])


# ---------- randomised mixed vs exhaustive oracle ----------

def decode_unit(text, pos):
    """(codepoint or pseudo, step) like the YEV decoder."""
    b = text[pos]
    if b < 128:
        return b, 1
    for want, lo, min_cp in ((2, 0xC0, 128), (3, 0xE0, 2048), (4, 0xF0, 65536)):
        if lo + (2 if want == 2 else 0) <= b <= lo + (0x1F if want == 2 else 0x0F if want == 3 else 0x07):
            if pos + want > len(text):
                return 0x110000 + b, 1
            cp = b & (0x1F if want == 2 else 0x0F if want == 3 else 0x07)
            for i in range(1, want):
                c = text[pos + i]
                if not 128 <= c <= 191:
                    return 0x110000 + b, 1
                cp = cp * 64 + (c - 128)
            if cp < min_cp or cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
                return 0x110000 + b, 1
            return cp, want
    return 0x110000 + b, 1


# AST: ('atom', render, predicate) ('cat',a,b) ('alt',a,b)
# ('star'|'plus'|'opt',a) ('grp',a)
def mixed_atom(rng):
    kind = rng.choice(["ulit", "udot", "uclass", "blit", "bdot",
                       "bclass", "bperl"])
    if kind == "ulit":
        cp = rng.choice([97, 98, 233])
        return ("atom", chr(cp).encode(),
                lambda t, p, cp=cp: decode_unit(t, p)[1]
                if decode_unit(t, p)[0] == cp else None)
    if kind == "udot":
        return ("atom", b".",
                lambda t, p: decode_unit(t, p)[1]
                if decode_unit(t, p)[0] != 10 else None)
    if kind == "uclass":
        return ("atom", b"[a-c]",
                lambda t, p: decode_unit(t, p)[1]
                if 97 <= decode_unit(t, p)[0] <= 99 else None)
    if kind == "blit":
        byte = rng.choice([0, 97, 255])
        return ("atom", rb"(?-u:\x%02X)" % byte,
                lambda t, p, byte=byte: 1 if t[p] == byte else None)
    if kind == "bdot":
        return ("atom", rb"(?-u:.)",
                lambda t, p: 1 if t[p] != 10 else None)
    if kind == "bclass":
        return ("atom", rb"(?-u:[0-9])",
                lambda t, p: 1 if 48 <= t[p] <= 57 else None)
    esc = rng.choice([rb"\d", rb"\w", rb"\s"])
    if esc == rb"\d":
        pred = lambda t, p: 1 if 48 <= t[p] <= 57 else None
    elif esc == rb"\w":
        pred = lambda t, p: 1 if (48 <= t[p] <= 57 or 65 <= t[p] <= 90
                                   or t[p] == 95 or 97 <= t[p] <= 122) else None
    else:
        pred = lambda t, p: 1 if t[p] in b"\t\n\x0b\x0c\r " else None
    return ("atom", rb"(?-u:" + esc + b")", pred)


def mixed_ast(rng, depth):
    if depth <= 0 or rng.random() < 0.35:
        return mixed_atom(rng)
    kind = rng.choice(["cat", "alt", "star", "plus", "opt", "grp",
                       "cat", "alt"])
    if kind in ("cat", "alt"):
        return (kind, mixed_ast(rng, depth - 1), mixed_ast(rng, depth - 1))
    return (kind, mixed_ast(rng, depth - 1))


def mixed_render(node):
    kind = node[0]
    if kind == "atom":
        return node[1]
    if kind == "cat":
        return mixed_render(node[1]) + mixed_render(node[2])
    if kind == "alt":
        return b"(?:" + mixed_render(node[1]) + b"|" + mixed_render(node[2]) + b")"
    if kind == "grp":
        return b"(" + mixed_render(node[1]) + b")"
    return b"(?:" + mixed_render(node[1]) + b")" + {
        "star": b"*", "plus": b"+", "opt": b"?"}[kind]


class ONFA:
    def __init__(self):
        self.st = []

    def new(self, kind, arg=None, o1=-1, o2=-1):
        self.st.append([kind, arg, o1, o2])
        return len(self.st) - 1

    def patch(self, outs, target):
        for s, slot in outs:
            self.st[s][2 + slot] = target

    def build(self, node):
        kind = node[0]
        if kind == "atom":
            s = self.new("atom", node[2])
            return s, [(s, 0)]
        if kind == "cat":
            s1, o1 = self.build(node[1])
            s2, o2 = self.build(node[2])
            self.patch(o1, s2)
            return s1, o2
        if kind == "alt":
            s1, o1 = self.build(node[1])
            s2, o2 = self.build(node[2])
            sp = self.new("split", None, s1, s2)
            return sp, o1 + o2
        if kind == "grp":
            return self.build(node[1])
        s1, o1 = self.build(node[1])
        if kind == "star":
            sp = self.new("split", None, s1, -1)
            self.patch(o1, sp)
            return sp, [(sp, 1)]
        if kind == "plus":
            sp = self.new("split", None, s1, -1)
            self.patch(o1, sp)
            return s1, [(sp, 1)]
        sp = self.new("split", None, s1, -1)  # opt
        return sp, o1 + [(sp, 1)]


def oracle_span(ast, text):
    nfa = ONFA()
    start, outs = nfa.build(ast)
    match = nfa.new("match")
    nfa.patch(outs, match)
    for s in range(len(text) + 1):
        best = -1
        visited = set()
        stack = [(start, s)]
        while stack:
            state, pos = stack.pop()
            if (state, pos) in visited:
                continue
            visited.add((state, pos))
            kind, arg, o1, o2 = nfa.st[state]
            if kind == "match":
                best = max(best, pos)
            elif kind == "split":
                stack.append((o1, pos))
                stack.append((o2, pos))
            elif pos < len(text):
                step = arg(text, pos)
                if step:
                    stack.append((o1, pos + step))
        if best >= 0:
            return (s, best)
    return None


def randomised_mixed(td):
    rng = random.Random(20261227)
    cases = []
    alphabet = [97, 98, 99, 48, 0, 255, 195, 169, 10, 32]
    for _ in range(300):
        ast = mixed_ast(rng, 4)
        text = bytes(rng.choice(alphabet)
                     for _ in range(rng.randrange(0, 9)))
        cases.append((mixed_render(ast), text, oracle_span(ast, text)))
    lines = []
    for i, (pat, text, _) in enumerate(cases):
        lines.append(
            f'println("c{i}=" + enc_span(regex11_search('
            f'&regex11_compile(&bs(&{bs(pat)})), &bs(&{bs(text)}))));')
    body = "fn main() -> Int {\n" + "\n".join(lines) + "\nreturn 0;\n}\n"
    out = run_probe(td, "rand_mixed.yev", body)
    bad = 0
    for i, (pat, text, expected) in enumerate(cases):
        want = "-1,-1" if expected is None else f"{expected[0]},{expected[1]}"
        if out[f"c{i}"] != want:
            bad += 1
            if bad <= 5:
                print(f"  mismatch pat={pat!r} text={text!r} "
                      f"want {want} got {out[f'c{i}']}")
    check(bad == 0, f"randomised mixed vs oracle ({len(cases)} cases)",
          f"{bad} mismatches")


# ---------- POSIX tag DFA vs walk ----------

def posix_ast(rng, depth, groups):
    if depth <= 0 or rng.random() < 0.3:
        return ("lit", rng.choice("ab"))
    kind = rng.choice(["cat", "alt", "star", "plus", "opt", "grp",
                       "cat", "alt"])
    if kind in ("cat", "alt"):
        return (kind, posix_ast(rng, depth - 1, groups),
                posix_ast(rng, depth - 1, groups))
    if kind == "grp":
        groups[0] += 1
        return ("grp", posix_ast(rng, depth - 1, groups))
    return (kind, posix_ast(rng, depth - 1, groups))


def posix_render(node):
    kind = node[0]
    if kind == "lit":
        return node[1]
    if kind == "cat":
        return posix_render(node[1]) + posix_render(node[2])
    if kind == "alt":
        return "(?:" + posix_render(node[1]) + "|" + posix_render(node[2]) + ")"
    if kind == "grp":
        return "(" + posix_render(node[1]) + ")"
    return "(?:" + posix_render(node[1]) + ")" + {
        "star": "*", "plus": "+", "opt": "?"}[kind]


POSIX_HELPERS = r"""
fn enc_posix(r: &Regex11Posix) -> String {
    return to_string(r.found) + "/" + to_string(r.complete)
        + "/" + enc_caps(&r.captures);
}
fn posix_walk_search(re: &Regex, text: &String) -> String {
    var start = 0;
    while start <= text.len() {
        let r = regex11_posix_walk_at_budget(re, text, start, 0);
        if r.found {
            return enc_posix(&r);
        }
        if !r.complete {
            return "incomplete";
        }
        start = start + regex_unit_len(text, start);
    }
    return "none";
}
"""


def posix_checks(td):
    curated = [
        ("(a|ab)(b?)", "ab", "true/true/0,2,0,2,2,2"),
        ("(a*)(a*)", "aa", "true/true/0,2,0,2,2,2"),
        ("(a|aa)*", "aa", "true/true/0,2,0,2"),
        ("((a)|(ab))", "ab", "true/true/0,2,0,2,-1,-1,0,2"),
        ("(a+)(a+)", "aaa", "true/true/0,3,0,2,2,3"),
        ("x(y)?z", "xz", "true/true/0,2,-1,-1"),
        ("x(y?)z", "xz", "true/true/0,2,1,1"),
        ("(a|b)*abb", "abb", None),
        ("((a|aa)+)+b", "aaab", None),
    ]
    rng = random.Random(4242)
    cases = []
    for _ in range(1200):
        groups = [0]
        ast = posix_ast(rng, 5, groups)
        if groups[0] == 0:
            continue
        pat = posix_render(ast)
        text = "".join(rng.choice("ab")
                       for _ in range(rng.randrange(0, 9)))
        cases.append((pat, text))
    # Counterexamples where keeping only the single best
    # capture vector per state is unsound (found by
    # randomised search against the exhaustive walk).
    for pat, text in [
            ("((((b))?)(((a)+)*|(ba|(a))))+", "aabbbb"),
            ("(ab|((((b|a))|((a))*))*)", "aaaabbab"),
            ("(ab|((((b|a))|((a))*))*)", "ab"),
            ("((((b)(a)*|((b))*)))*", "bbaa"),
            ("((((a|ba))|b))*", "aaaaba")]:
        cases.append((pat, text))
    lines = []
    for i, (pat, text, _) in enumerate(curated):
        lines.append(
            f'println("p{i}=" + enc_posix(&regex11_posix_search('
            f'&bs(&{bs(pat.encode())}), &bs(&{bs(text.encode())}))));')
    for i, (pat, text) in enumerate(cases):
        lines.append(
            f'match regex_compile(&bs(&{bs(pat.encode())})) {{ '
            f'Some(re) => {{ '
            f'let t = regex11_posix_captures(&re, &bs(&{bs(text.encode())})); '
            f'let w = posix_walk_search(&re, &bs(&{bs(text.encode())})); '
            f'println("r{i}=" + enc_posix(&t) + "|" + w); }}, '
            f'None => {{ println("r{i}=badpat"); }} }};')
    # Pathological: walk exhausts a 30k budget on 120 a's
    # (it needed 38k steps for 60), the DFA finishes in ~3k.
    lines.append(
        'match regex_compile(&"((a|aa)+)+b") { Some(re) => { '
        'var text = ""; var i = 0; '
        'while i < 120 { text += "a"; i = i + 1; } '
        'let t = regex11_posix_captures_at_budget(&re, &text, 0, 0); '
        'let w = regex11_posix_walk_at_budget(&re, &text, 0, 30000); '
        'println("patho-tdfa=" + to_string(t.found) + "/" '
        '+ to_string(t.complete) + "/" + to_string(t.steps)); '
        'println("patho-walk=" + to_string(w.complete) + "/" '
        '+ to_string(w.steps)); }, '
        'None => { println("patho-tdfa=bad"); } };')
    lines.append(
        'match regex_compile(&"(a|aa)*") { Some(re) => { '
        'var text = ""; var i = 0; '
        'while i < 40 { text += "a"; i = i + 1; } '
        'let t = regex11_posix_captures_at(&re, &text, 0); '
        'println("patho2=" + enc_posix(&t) + "/" '
        '+ to_string(t.steps)); }, '
        'None => { println("patho2=bad"); } };')
    lines.append(
        'println("pmixed1=" + enc_posix(&regex11_posix_search_mixed('
        '&bs(&' + bs(rb"((?-u:a|aa))") + '), &bs(&' + bs(b"aa") + "))));")
    lines.append(
        'println("pmixed2=" + enc_posix(&regex11_posix_search_mixed('
        '&bs(&' + bs("(é|(?-u:.))b".encode()) + '), &bs(&'
        + bs("éb".encode()) + "))));")
    body = POSIX_HELPERS + "fn main() -> Int {\n" + "\n".join(lines) \
        + "\nreturn 0;\n}\n"
    out = run_probe(td, "posix.yev", body)
    for i, (pat, text, expected) in enumerate(curated):
        if expected is not None:
            check(out[f"p{i}"] == expected,
                  f"posix curated {pat} on {text!r}",
                  f"want {expected} got {out[f'p{i}']}")
    bad = 0
    for i, (pat, text) in enumerate(cases):
        tdfa, _, walk = out[f"r{i}"].partition("|")
        # walk search reports "none" for no match; DFA caps
        # are all -1 then. Normalise.
        if walk == "none":
            ok = tdfa.startswith("false/true/")
        else:
            ok = tdfa == walk
        if not ok:
            bad += 1
            if bad <= 5:
                print(f"  posix mismatch pat={pat!r} text={text!r} "
                      f"tdfa={tdfa} walk={walk}")
    check(bad == 0,
          f"posix tag DFA vs walk ({len(cases)} randomised cases)",
          f"{bad} mismatches")
    check(out["pmixed1"] == "true/true/0,2,0,2",
          "posix mixed byte group longest", out["pmixed1"])
    check(out["pmixed2"] == "true/true/0,3,0,2",
          "posix mixed unicode group", out["pmixed2"])
    tdfa = out["patho-tdfa"].split("/")
    check(tdfa[0] == "false" and tdfa[1] == "true"
          and int(tdfa[2]) < 30000,
          "pathological posix: DFA complete, bounded steps",
          out["patho-tdfa"])
    check(out["patho-walk"].startswith("false/"),
          "pathological posix: walk exhausts budget",
          out["patho-walk"])
    check(out["patho2"].startswith("true/true/0,40,38,40/"),
          "posix (a|aa)* on 40 a's: longest last iteration",
          out["patho2"])


# ---------- single-pass search vs per-start reference ----------

SEARCH_HELPERS = r"""
fn ref_search(re: &Regex, text: &String, from: Int,
              any_start: Bool) -> String {
    var pos = from;
    if pos < 0 {
        pos = 0;
    }
    while pos <= text.len() {
        let end = regex_simulate_from(re, text, pos);
        if end >= 0 {
            return to_string(pos) + "," + to_string(end);
        }
        if any_start {
            pos = pos + 1;
        } else {
            pos = pos + regex_unit_len(text, pos);
        }
    }
    return "none";
}
fn ref_captures(re: &Regex, text: &String,
                any_start: Bool) -> String {
    var pos = 0;
    while pos <= text.len() {
        match regex_captures_at(re, text, pos) {
            Some(caps) => {
                return enc_caps(&caps);
            },
            None => {}
        };
        if any_start {
            pos = pos + 1;
        } else {
            pos = pos + regex_unit_len(text, pos);
        }
    }
    return "none";
}
fn ref_find_all(re: &Regex, text: &String,
                any_start: Bool) -> String {
    var spans: List<Int> = [];
    var pos = 0;
    var done = false;
    while !done && pos <= text.len() {
        var found = -1;
        var found_end = -1;
        var start = pos;
        while start <= text.len() && found < 0 {
            let end = regex_simulate_from(re, text, start);
            if end >= 0 {
                found = start;
                found_end = end;
            }
            if any_start {
                start = start + 1;
            } else {
                start = start + regex_unit_len(text, start);
            }
        }
        if found < 0 {
            done = true;
        } else {
            spans.push(found);
            spans.push(found_end);
            if found_end > found {
                pos = found_end;
            } else if any_start {
                pos = found_end + 1;
            } else {
                pos = found_end + regex_unit_len(text, found_end);
            }
        }
    }
    return enc_caps(&spans);
}
fn ref_bytes_search(re: &RegexBytes, text: &String) -> String {
    var pos = 0;
    while pos <= text.len() {
        let end = regex_bytes_simulate_from(re, text, pos);
        if end >= 0 {
            return to_string(pos) + "," + to_string(end);
        }
        pos = pos + 1;
    }
    return "none";
}
"""


def search_checks(td):
    patterns = [
        "a+b", "(a|ab)(b?)", r"\X+", r"\b\w+\b", "^a|b$", "a*?b",
        "[a-c]+", r"\d+", "é+", "(?i)ab", "a{2,3}", "(a+)+b",
        r"\s+", "[^a]+", "a|", "(|a)b", r"\p{L}+", "(?m)^b",
        "a$", r"\Aab", r"ab\z", "(a*)(a*)", ".*b", ".+",
        r"\b{start}\w+", "(?s).+", "[[:alpha:]]+",
    ]
    texts = ["", "aab", "xxaabb", "éé", "a b c", "123a45", "abab",
             "b\na", "aaab", "xyz", "aé b", "ba", "aaaa", "a\nb"]
    lines = []
    idx = 0
    for pat in patterns:
        for text in texts:
            for mode, compile_fn in (("long", "regex_compile"),
                                     ("first", "regex_compile_first")):
                lines.append(
                    f'match {compile_fn}(&bs(&{bs(pat.encode())})) {{ '
                    f'Some(re) => {{ '
                    f'println("s{idx}=" + enc_opt_span(regex_search(&re, &bs(&{bs(text.encode())}))) '
                    f'+ "|" + ref_search(&re, &bs(&{bs(text.encode())}), 0, false) '
                    f'+ "|" + enc_opt_span(regex_search_from(&re, &bs(&{bs(text.encode())}), 1)) '
                    f'+ "|" + ref_search(&re, &bs(&{bs(text.encode())}), 1, false) '
                    f'+ "|" + enc_opt_caps(regex_captures(&re, &bs(&{bs(text.encode())}))) '
                    f'+ "|" + ref_captures(&re, &bs(&{bs(text.encode())}), false) '
                    f'+ "|" + enc_caps(&regex_find_all(&re, &bs(&{bs(text.encode())}))) '
                    f'+ "|" + ref_find_all(&re, &bs(&{bs(text.encode())}), false)); }}, '
                    f'None => {{ println("s{idx}=badpat"); }} }};')
                idx += 1
    # byte engine vs per-start reference
    byte_patterns = [rb"a.c", rb"[0-9]+", rb"\w+", rb"a+b", rb"[^a]+",
                     rb"\bfoo\b", rb"a$"]
    byte_texts = [b"", b"a\xffc", b"xx123yy", b" foo ", b"aaab",
                  b"\xff\xfe", b"ba\n"]
    bidx = 0
    for pat in byte_patterns:
        for text in byte_texts:
            lines.append(
                f'match regex_bytes_compile(&bs(&{bs(pat)})) {{ '
                f'Some(re) => {{ '
                f'println("b{bidx}=" + enc_opt_span(regex_bytes_search(&re, &bs(&{bs(text)}))) '
                f'+ "|" + ref_bytes_search(&re, &bs(&{bs(text)})) '
                f'+ "|" + enc_caps(&regex_bytes_find_all(&re, &bs(&{bs(text)})))); }}, '
                f'None => {{ println("b{bidx}=badpat"); }} }};')
            bidx += 1
    # mixed any-start vs per-byte-start reference
    mixed_patterns = ["é(?-u:.)é".encode(), rb"(?-u:\xff)+a",
                      "a(?-u:[0-9]*)é".encode(), rb"(?-u:.)+",
                      rb"(a(?-u:.)(?u)b)+"]
    mixed_texts = [b"", "é".encode() + b"\xff" + "é".encode(),
                   b"\xff\xffa", b"a123" + "é".encode(), b"a\x00ba\x01b"]
    midx = 0
    for pat in mixed_patterns:
        for text in mixed_texts:
            lines.append(
                f'match regex_compile_mixed(&bs(&{bs(pat)})) {{ '
                f'Some(re) => {{ '
                f'println("m{midx}=" + enc_opt_span(regex_search_any_start(&re, &bs(&{bs(text)}))) '
                f'+ "|" + ref_search(&re, &bs(&{bs(text)}), 0, true) '
                f'+ "|" + enc_opt_caps(regex_captures_any_start(&re, &bs(&{bs(text)}))) '
                f'+ "|" + ref_captures(&re, &bs(&{bs(text)}), true) '
                f'+ "|" + enc_caps(&regex_find_all_any_start(&re, &bs(&{bs(text)}))) '
                f'+ "|" + ref_find_all(&re, &bs(&{bs(text)}), true)); }}, '
                f'None => {{ println("m{midx}=badpat"); }} }};')
            midx += 1
    body = SEARCH_HELPERS + "fn main() -> Int {\n" + "\n".join(lines) \
        + "\nreturn 0;\n}\n"
    out = run_probe(td, "search_ref.yev", body)
    bad = 0
    for i in range(idx):
        parts = out[f"s{i}"].split("|")
        if len(parts) != 8 or parts[0] != parts[1] or parts[2] != parts[3] \
                or parts[4] != parts[5] or parts[6] != parts[7]:
            bad += 1
            if bad <= 5:
                print(f"  search mismatch s{i}: {out[f's{i}']}")
    check(bad == 0,
          f"single-pass search/captures/find-all vs per-start "
          f"reference ({idx} pattern/text/mode cases)",
          f"{bad} mismatches")
    bad = 0
    for i in range(bidx):
        parts = out[f"b{i}"].split("|")
        if len(parts) != 3 or parts[0] != parts[1]:
            bad += 1
            print(f"  byte search mismatch b{i}: {out[f'b{i}']}")
    check(bad == 0, f"byte single-pass vs reference ({bidx} cases)")
    bad = 0
    for i in range(midx):
        parts = out[f"m{i}"].split("|")
        if len(parts) != 6 or parts[0] != parts[1] or parts[2] != parts[3] \
                or parts[4] != parts[5]:
            bad += 1
            print(f"  mixed search mismatch m{i}: {out[f'm{i}']}")
    check(bad == 0, f"mixed any-start vs reference ({midx} cases)")


def python_re_checks(td):
    # Leftmost-first spans/captures vs Python re (patterns
    # chosen where the engines' semantics agree).
    rng = random.Random(99)
    patterns = [r"a+b", r"(a|ab)(b?)", r"[a-c]+", r"\d+", r"a*?b",
                r"(a+)(a+)", r"x(y)?z", r"[0-9]{2,3}", r"(ab|a)(b?)",
                r"\w+", r"a.c", r"(a|b)*abb"]
    texts = ["", "aab", "xxaabb", "123a45", "abab", "aaab", "xyz",
             "xz", "abb", "abc123", "ba"]
    cases = [(p, t) for p in patterns for t in texts]
    lines = []
    for i, (pat, text) in enumerate(cases):
        lines.append(
            f'match regex_compile_first(&bs(&{bs(pat.encode())})) {{ '
            f'Some(re) => {{ println("y{i}=" '
            f'+ enc_opt_caps(regex_captures(&re, &bs(&{bs(text.encode())})))); }}, '
            f'None => {{ println("y{i}=badpat"); }} }};')
    body = "fn main() -> Int {\n" + "\n".join(lines) + "\nreturn 0;\n}\n"
    out = run_probe(td, "python_re.yev", body)
    bad = 0
    for i, (pat, text) in enumerate(cases):
        m = re.search(pat, text)
        if m is None:
            want = "none"
        else:
            spans = []
            for g in range(0, (m.lastindex or 0) + 1):
                spans.extend(m.span(g))
            # pad groups that did not participate / trailing
            ngroups = re.compile(pat).groups
            spans = []
            for g in range(ngroups + 1):
                spans.extend(m.span(g))
            want = ",".join(str(x) for x in spans)
        if out[f"y{i}"] != want:
            bad += 1
            if bad <= 5:
                print(f"  python re mismatch {pat!r} {text!r} "
                      f"want {want} got {out[f'y{i}']}")
    check(bad == 0,
          f"leftmost-first captures vs Python re ({len(cases)} cases)",
          f"{bad} mismatches")


def worst_case_checks(td):
    body = r"""
fn repeat_a(n: Int) -> String {
    var text = "";
    var i = 0;
    while i < n {
        text += "a";
        i = i + 1;
    }
    return text;
}
fn main() -> Int {
    let text = repeat_a(5000) + "c";
    match regex_compile(&"a+b") {
        Some(re) => {
            let (found, steps) = regex_leftmost_start_from(
                &re, &text, 0, false);
            println("wc1=" + to_string(found) + "/"
                + to_string(steps) + "/"
                + to_string(re.kinds.len()));
            println("wc1-search=" + enc_opt_span(
                regex_search(&re, &text)));
        },
        None => { println("wc1=bad"); }
    };
    let text2 = repeat_a(2000) + "c";
    match regex_compile(&"(a|aa)+b") {
        Some(re) => {
            let (found, steps) = regex_leftmost_start_from(
                &re, &text2, 0, false);
            println("wc2=" + to_string(found) + "/"
                + to_string(steps) + "/"
                + to_string(re.kinds.len()));
        },
        None => { println("wc2=bad"); }
    };
    match regex_bytes_compile(&"a+b") {
        Some(re) => {
            let (found, steps) =
                regex_bytes_leftmost_start_from(&re, &text, 0);
            println("wc3=" + to_string(found) + "/"
                + to_string(steps) + "/"
                + to_string(re.kinds.len()));
        },
        None => { println("wc3=bad"); }
    };
    let text3 = repeat_a(5000) + "b";
    match regex_compile(&"[^b]*b") {
        Some(re) => {
            println("wc4=" + enc_opt_span(
                regex_search(&re, &text3)));
        },
        None => { println("wc4=bad"); }
    };
    // Match only at the very end, many candidate starts:
    // "b" + a*5000 + "b" searched for a+b.
    let text4 = "b" + repeat_a(5000) + "b";
    match regex_compile(&"a+b") {
        Some(re) => {
            let (found, steps) = regex_leftmost_start_from(
                &re, &text4, 0, false);
            println("wc5=" + to_string(found) + "/"
                + to_string(steps));
            println("wc5-search=" + enc_opt_span(
                regex_search(&re, &text4)));
        },
        None => { println("wc5=bad"); }
    };
    return 0;
}
"""
    out = run_probe(td, "worst.yev", body)
    for label, n in (("wc1", 5001), ("wc2", 2001), ("wc3", 5001)):
        found, steps, states = (int(x) for x in out[label].split("/"))
        check(found == -1 and steps <= 20 * n * states,
              f"{label} no-match scan is O(text x states)",
              out[label])
        print(f"    {label}: steps={steps} text={n} states={states} "
              f"(per-start shape would be ~{n * n // 2} start-steps)")
    check(out["wc1-search"] == "none", "wc1 search none")
    check(out["wc4"] == "0,5001", "wc4 long match", out["wc4"])
    found, steps = (int(x) for x in out["wc5"].split("/"))
    check(found == 1 and steps <= 20 * 5002 * 10,
          "wc5 late match scan bounded", out["wc5"])
    check(out["wc5-search"] == "1,5002", "wc5 span", out["wc5-search"])


def main():
    with tempfile.TemporaryDirectory() as td:
        curated(td)
        randomised_mixed(td)
        posix_checks(td)
        search_checks(td)
        python_re_checks(td)
        worst_case_checks(td)
    print(f"closure25-d: {CHECKS} checks passed")


if __name__ == "__main__":
    main()
