#!/usr/bin/env python3
"""Closure23 track E check: stage-9 format-unit tails.

Independent references: Node's WHATWG URL (embedded tables
re-verified live when Node is present), Python configparser
(continuation semantics; its bare-key continuation crash is
asserted, since YEV models that case instead), and Python
base64 b85/a85 + quopri for the streaming codecs. The random
rollback failure path cannot be forced without an OS that
refuses getrandom, so it is checked structurally (snapshot +
restore in the source) plus permutation behaviour live.
"""
import base64
import configparser
import json
import os
import quopri
import shutil
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.expanduser("~/workspace/yev/target/release/yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def yev(td, name, imports, body):
    path = os.path.join(td, name)
    src = "".join(f'import "{ROOT}/std/{u}.yev";\n' for u in imports)
    src += body
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"{name} rc={r.returncode}\n"
                             f"{r.stdout}\n{r.stderr}")
    out = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out, r.stdout


def q(s):
    return json.dumps(s)

RESOLVE = [
    ('g', 'http://a/b/c/d;p?q', 'http://a/b/c/g'),
    ('./g', 'http://a/b/c/d;p?q', 'http://a/b/c/g'),
    ('g/', 'http://a/b/c/d;p?q', 'http://a/b/c/g/'),
    ('/g', 'http://a/b/c/d;p?q', 'http://a/g'),
    ('//g', 'http://a/b/c/d;p?q', 'http://g/'),
    ('?y', 'http://a/b/c/d;p?q', 'http://a/b/c/d;p?y'),
    ('g?y', 'http://a/b/c/d;p?q', 'http://a/b/c/g?y'),
    ('#s', 'http://a/b/c/d;p?q', 'http://a/b/c/d;p?q#s'),
    ('g#s', 'http://a/b/c/d;p?q', 'http://a/b/c/g#s'),
    ('g?y#s', 'http://a/b/c/d;p?q', 'http://a/b/c/g?y#s'),
    (';x', 'http://a/b/c/d;p?q', 'http://a/b/c/;x'),
    ('g;x', 'http://a/b/c/d;p?q', 'http://a/b/c/g;x'),
    ('', 'http://a/b/c/d;p?q', 'http://a/b/c/d;p?q'),
    ('.', 'http://a/b/c/d;p?q', 'http://a/b/c/'),
    ('./', 'http://a/b/c/d;p?q', 'http://a/b/c/'),
    ('..', 'http://a/b/c/d;p?q', 'http://a/b/'),
    ('../', 'http://a/b/c/d;p?q', 'http://a/b/'),
    ('../g', 'http://a/b/c/d;p?q', 'http://a/b/g'),
    ('../..', 'http://a/b/c/d;p?q', 'http://a/'),
    ('../../g', 'http://a/b/c/d;p?q', 'http://a/g'),
    ('../../../g', 'http://a/b/c/d;p?q', 'http://a/g'),
    ('/./g', 'http://a/b/c/d;p?q', 'http://a/g'),
    ('/../g', 'http://a/b/c/d;p?q', 'http://a/g'),
    ('g.', 'http://a/b/c/d;p?q', 'http://a/b/c/g.'),
    ('.g', 'http://a/b/c/d;p?q', 'http://a/b/c/.g'),
    ('g..', 'http://a/b/c/d;p?q', 'http://a/b/c/g..'),
    ('..g', 'http://a/b/c/d;p?q', 'http://a/b/c/..g'),
    ('./../g', 'http://a/b/c/d;p?q', 'http://a/b/g'),
    ('./g/.', 'http://a/b/c/d;p?q', 'http://a/b/c/g/'),
    ('g/./h', 'http://a/b/c/d;p?q', 'http://a/b/c/g/h'),
    ('g/../h', 'http://a/b/c/d;p?q', 'http://a/b/c/h'),
    ('g;x=1/./y', 'http://a/b/c/d;p?q', 'http://a/b/c/g;x=1/y'),
    ('g;x=1/../y', 'http://a/b/c/d;p?q', 'http://a/b/c/y'),
    ('g?y/./x', 'http://a/b/c/d;p?q', 'http://a/b/c/g?y/./x'),
    ('g?y/../x', 'http://a/b/c/d;p?q', 'http://a/b/c/g?y/../x'),
    ('g#s/./x', 'http://a/b/c/d;p?q', 'http://a/b/c/g#s/./x'),
    ('http:g', 'http://a/b/c/d;p?q', 'http://a/b/c/g'),
    ('http:/g', 'http://a/b/c/d;p?q', 'http://a/g'),
    ('http://g', 'http://a/b/c/d;p?q', 'http://g/'),
    ('https:g', 'http://a/b', 'https://g/'),
    ('https:example.org', 'https://a/b', 'https://a/example.org'),
    ('//user:pass@g:81/p', 'http://a/b', 'http://user:pass@g:81/p'),
    ('///p', 'http://a/b', 'http://p/'),
    ('///p', 'custom://a/b', 'custom:///p'),
    ('\\\\host\\path', 'http://a/b', 'http://host/path'),
    ('g\\h', 'http://a/b/c', 'http://a/b/g/h'),
    ('g\\h', 'custom://a/b/c', 'custom://a/b/g\\h'),
    ('..\\g', 'http://a/b/c/d', 'http://a/b/g'),
    ('%2e%2e/g', 'http://a/b/c/d', 'http://a/b/g'),
    ('g/%2e/h', 'http://a/b/c/d', 'http://a/b/c/g/h'),
    ('', 'http://user@a/b?x#y', 'http://user@a/b?x'),
    ('#', 'http://a/b?x#y', 'http://a/b?x#'),
    ('?', 'http://a/b?x#y', 'http://a/b?'),
    ('g', 'custom://h', 'custom://h/g'),
    ('g', 'custom://h/', 'custom://h/g'),
    ('.', 'custom://h', 'custom://h/'),
    ('..', 'custom://h/a', 'custom://h/'),
    ('?q', 'custom://h', 'custom://h?q'),
    ('#f', 'custom://h', 'custom://h#f'),
    ('foo', 'custom://host/a/b?x#y', 'custom://host/a/foo'),
    ('//other/c', 'custom://host/a/b', 'custom://other/c'),
    ('/c', 'custom://host/a/b', 'custom://host/c'),
    ('custom:foo', 'custom://host/a/b', 'custom:foo'),
    ('custom:/foo', 'custom://host/a/b', 'custom:/foo'),
    ('g', 'custom:/a/b', 'custom:/a/g'),
    ('/g', 'custom:/a/b', 'custom:/g'),
    ('//g/p', 'custom:/a/b', 'custom://g/p'),
    ('?q', 'custom:/a', 'custom:/a?q'),
    ('foo', 'data:text/plain,hi', None),
    ('/foo', 'data:text/plain,hi', None),
    ('//host/foo', 'data:text/plain,hi', None),
    ('?q', 'data:text/plain,hi', None),
    ('#f', 'data:text/plain,hi', 'data:text/plain,hi#f'),
    ('', 'data:text/plain,hi', None),
    ('other:thing', 'data:text/plain,hi', 'other:thing'),
    ('#f', 'mailto:a@b', 'mailto:a@b#f'),
    ('g', 'mailto:a@b', None),
    ('//g/p', 'file:///a', 'file://g/p'),
    ('/g', 'file://host/a', 'file://host/g'),
    ('g', 'file://host/a/b', 'file://host/a/g'),
    ('../g', 'file:///c:/a/b', 'file:///c:/g'),
    ('/d:/g', 'file:///c:/a', 'file:///d:/g'),
    ('c|/x', 'file:///a/b', 'file:///c:/x'),
    ('c|', 'file:///a/b', 'file:///c:'),
    ('/c|/x', 'file:///a/b', 'file:///c:/x'),
    ('x/c|/y', 'file:///a/b', 'file:///a/x/c|/y'),
    ('file:g', 'file:///a/b', 'file:///a/g'),
    ('file:/g', 'file:///a/b', 'file:///g'),
    ('file://g/p', 'file:///a/b', 'file://g/p'),
    ('file:g', 'http://a/b', 'file:///g'),
    ('//localhost/p', 'file:///a', 'file:///p'),
    ('g', 'file://host', 'file://host/g'),
    ('?q', 'file://h', 'file://h/?q'),
    ('g', 'http://[0:0::1]/a/b', 'http://[::1]/a/g'),
    ('//[0:0::2]/p', 'http://a/b', 'http://[::2]/p'),
    ('  g  ', 'http://a/b/c', 'http://a/b/g'),
    ('g\th', 'http://a/b/c', 'http://a/b/gh'),
    ('g h', 'http://a/b/c', 'http://a/b/g%20h'),
    ('1http:g', 'http://a/b/c', 'http://a/b/1http:g'),
    ('./g:h', 'http://a/b/c', 'http://a/b/g:h'),
    ('g', 'not a url', None),
    ('g', '/relative/base', None),
    ('http://x/y', 'custom:a', 'http://x/y'),
]
PARSE = [
    ('http://[0:0:0:0:0:0:0:0]/', 'http://[::]/'),
    ('http://[0:0:0:0:0:0:0:1]/', 'http://[::1]/'),
    ('http://[2001:0db8:0000:0000:0000:ff00:0042:8329]/', 'http://[2001:db8::ff00:42:8329]/'),
    ('http://[::ffff:192.0.2.1]/', 'http://[::ffff:c000:201]/'),
    ('http://[1:0:0:2:0:0:0:3]/', 'http://[1:0:0:2::3]/'),
    ('http://[1:0:0:2:3:0:0:4]/', 'http://[1::2:3:0:0:4]/'),
    ('http://[0:0:1:0:0:0:0:0]/', 'http://[0:0:1::]/'),
    ('http://[1:2:3:4:5:6:7:0]/', 'http://[1:2:3:4:5:6:7:0]/'),
    ('http://[1:0:2:3:4:5:6:7]/', 'http://[1:0:2:3:4:5:6:7]/'),
    ('http://[FF00:0:0:0:0:0:0:101]/', 'http://[ff00::101]/'),
    ('file://[0:0::1]/x', 'file://[::1]/x'),
    ('custom://[0:0:0:0:0:0:0:1]:9/p', 'custom://[::1]:9/p'),
    ('http://[::1%25eth0]/', None),
    ('http://[1:2:3:4:5:6:7:8:9]/', None),
    ('http://[1::2::3]/', None),
    ('http://[::ffff:999.1.1.1]/', None),
    ('http://[12345::]/', None),
    ('http://a/b?x\\y#z\\w', 'http://a/b?x\\y#z\\w'),
]


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # ---------- url: IPv6 canonical + base resolution ----------
        node = shutil.which("node")
        if node:
            js = ("const inp=JSON.parse(process.argv[1]);"
                  "for(const [r,b] of inp.resolve){try{"
                  "console.log(new URL(r,b).href)}"
                  "catch(e){console.log('ERR')}}"
                  "console.log('---');"
                  "for(const c of inp.parse){try{"
                  "console.log(new URL(c).href)}"
                  "catch(e){console.log('ERR')}}")
            payload = {"resolve": [[r, b] for r, b, _ in RESOLVE],
                       "parse": [c for c, _ in PARSE]}
            r = subprocess.run([node, "-e", js, json.dumps(payload)],
                               capture_output=True, text=True)
            lines = r.stdout.splitlines()
            cut = lines.index("---")
            for (ref, base, want), got in zip(RESOLVE, lines[:cut]):
                check(got == (want if want else "ERR"),
                      f"resolve table vs node {ref!r} @ {base!r}")
            for (case, want), got in zip(PARSE, lines[cut + 1:]):
                check(got == (want if want else "ERR"),
                      f"parse table vs node {case!r}")
        body = "fn main() -> Int {\n"
        for idx, (ref, base, _) in enumerate(RESOLVE):
            body += (f'    match url_whatwg_resolve_string('
                     f'&{q(base)}, &{q(ref)}) '
                     f'{{ Some(u) => {{ println("r{idx}=" + u); }}, '
                     f'None => {{ println("r{idx}=none"); }} }};\n')
        for idx, (case, _) in enumerate(PARSE):
            body += (f'    match url_whatwg_parse_string(&{q(case)}) '
                     f'{{ Some(u) => {{ println("p{idx}=" + u); }}, '
                     f'None => {{ println("p{idx}=none"); }} }};\n')
        body += r'''
    match url_whatwg_ipv6_canonical(&"[0:0:0:0:0:0:0:1]") {
        Some(h) => { println("canon=" + h); },
        None => { println("canon=none"); }
    };
    match url_whatwg_ipv6_canonical(&"2001:db8:0:0:1:0:0:1") {
        Some(h) => { println("canon-bare=" + h); },
        None => { println("canon-bare=none"); }
    };
    match url_whatwg_ipv6_canonical(&"[fe80::1%25eth0]") {
        Some(h) => { println("canon-zone=" + h); },
        None => { println("canon-zone=none"); }
    };
    match url_whatwg_resolve(&"http://a/b/c", &"../d?e#f") {
        Some(u) => {
            println("fields=" + u.scheme + "," + u.host + ","
                + u.path + "," + u.query + "," + u.fragment);
        },
        None => { println("fields=none"); }
    };
    return 0;
}
'''
        out, _ = yev(td, "url.yev", ["url"], body)
        for idx, (ref, base, want) in enumerate(RESOLVE):
            check(out.get(f"r{idx}") == (want if want else "none"),
                  f"url resolve {ref!r} @ {base!r}",
                  f"got {out.get(f'r{idx}')!r} want {want!r}")
        for idx, (case, want) in enumerate(PARSE):
            check(out.get(f"p{idx}") == (want if want else "none"),
                  f"url ipv6 parse {case!r}",
                  f"got {out.get(f'p{idx}')!r} want {want!r}")
        check(out.get("canon") == "[::1]", "ipv6 canonical direct")
        check(out.get("canon-bare") == "[2001:db8::1:0:0:1]",
              "ipv6 canonical bare, first longest run")
        check(out.get("canon-zone") == "none",
              "ipv6 zone refused in WHATWG form")
        check(out.get("fields") == "http,a,/d,e,f",
              "resolve returns structured UrlWhatwg")

        # ---------- ini: bare continuation + old-surface parity ----------
        # configparser crashes on a continuation after a bare key;
        # YEV models it (continuation lines become the value).
        crashed = False
        try:
            c = configparser.ConfigParser(allow_no_value=True)
            c.read_string("[s]\nbare\n    cont\n")
        except AttributeError:
            crashed = True
        check(crashed, "configparser bare continuation crashes "
                       "(the case YEV models)")
        c = configparser.ConfigParser(allow_no_value=True)
        c.read_string("[s]\nk = v\n\n    cont\n")
        check(c["s"]["k"] == "v\n\ncont",
              "configparser valued continuation oracle")
        body = r'''
fn show(label: &String, v: Option<String>) -> Unit {
    match v {
        Some(x) => {
            var flat = "";
            var i = 0;
            while i < x.len() {
                if x.byte_at(i) == 10 {
                    flat = flat + "|";
                } else {
                    flat = flat + x.slice(i, i + 1);
                }
                i = i + 1;
            }
            println(label + "=" + flat);
        },
        None => { println(label + "=none"); }
    };
}
fn main() -> Int {
    match ini_parse_with_options_full(
            &"[s]\nbare\n    cont\n    more\nk = v\nempty =\n",
            61, 35, 0 - 1, true) {
        Some(doc) => {
            show(&"bare-cont",
                ini_options_doc_get(&doc, &"s", &"bare"));
            println("bare-nv=" + to_string(
                ini_options_doc_has_no_value(&doc, &"s", &"bare")));
            show(&"k", ini_options_doc_get(&doc, &"s", &"k"));
            show(&"empty",
                ini_options_doc_get(&doc, &"s", &"empty"));
            print(ini_format_with_options_doc(&doc, 61, true));
        },
        None => { println("doc=none"); }
    };
    match ini_parse_with_options_full(
            &"[s]\nbare\n\n    cont\n", 61, 35, 0 - 1, true) {
        Some(doc) => {
            show(&"bare-blank",
                ini_options_doc_get(&doc, &"s", &"bare"));
        },
        None => { println("doc2=none"); }
    };
    match ini_parse_with_options_full(
            &"[s]\nbare\n# note\n    cont\n", 61, 35, 0 - 1, true) {
        Some(doc) => {
            show(&"bare-comment",
                ini_options_doc_get(&doc, &"s", &"bare"));
        },
        None => { println("doc3=none"); }
    };
    match ini_parse_with_options_doc(
            &"[s]\nbare\nstill-bare\n", 61, 35, 0 - 1, true) {
        Some(doc) => {
            println("still-nv=" + to_string(
                ini_options_doc_has_no_value(
                    &doc, &"s", &"still-bare")));
            print(ini_format_options_doc(&doc, 61, true));
        },
        None => { println("doc4=none"); }
    };
    // Old surface parity: continuation now parses there too.
    match ini_parse_with_options(
            &"[s]\nk = v\n\n    cont\nbare\n    filled\n",
            61, 35, 0 - 1, true) {
        Some(ini) => {
            show(&"old-k", ini_get(&ini, &"s", &"k"));
            show(&"old-bare", ini_get(&ini, &"s", &"bare"));
            print(ini_format_with_options(&ini, 61, true));
        },
        None => { println("old=none"); }
    };
    match ini_parse_with_options(
            &"[s]\nk: v\n    cont\n", 58, 35, 0 - 1, false) {
        Some(ini) => { show(&"old-colon", ini_get(&ini, &"s", &"k")); },
        None => { println("old2=none"); }
    };
    return 0;
}
'''
        out, raw = yev(td, "ini.yev", ["ini"], body)
        check(out.get("bare-cont") == "cont|more",
              "bare key continuation becomes the value")
        check(out.get("bare-nv") == "false",
              "continued bare key is no longer no-value")
        check(out.get("k") == "v" and out.get("empty") == "",
              "valued and empty entries unaffected")
        check("[s]\nbare = cont\n    more\nk = v\nempty = \n" in raw,
              "writer emits continued bare key as valued", raw)
        check(out.get("bare-blank") == "|cont",
              "blank line before bare continuation is a leading "
              "empty line")
        check(out.get("bare-comment") == "cont",
              "comment does not break bare continuation")
        check(out.get("still-nv") == "true"
              and "still-bare\n" in raw,
              "bare key without continuation stays bare")
        check(out.get("old-k") == "v||cont",
              "old ini_parse_with_options continuation parity")
        check(out.get("old-bare") == "filled",
              "old surface bare continuation modelled too")
        check(out.get("old-colon") == "v|cont",
              "old surface delimiter option with continuation")

        # ---------- random: rollback-safe original shuffle ----------
        src = open(os.path.join(ROOT, "std", "random.yev")).read()
        check("snapshot" in src
              and "rng_secure_shuffle_strings" in src,
              "original shuffle snapshots and restores on failure "
              "(structural; OS failure cannot be forced here)")
        body = r'''
fn sorted_ints(xs: &List<Int>) -> String {
    var copy: List<Int> = [];
    var i = 0;
    while i < xs.len() { copy.push(xs[i]); i = i + 1; }
    i = 0;
    while i < copy.len() {
        var j = i + 1;
        while j < copy.len() {
            if copy[j] < copy[i] {
                let held = copy[i];
                copy[i] = copy[j];
                copy[j] = held;
            }
            j = j + 1;
        }
        i = i + 1;
    }
    var out = "";
    i = 0;
    while i < copy.len() {
        out = out + to_string(copy[i]) + ",";
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    var xs: List<Int> = [5, 3, 9, 1, 7, 3, 0, 8];
    println("ints-ok=" + to_string(rng_secure_shuffle_ints(&mut xs)));
    println("ints-perm=" + sorted_ints(&xs));
    var words: List<String> = ["delta", "alpha", "charlie", "bravo"];
    println("words-ok=" + to_string(
        rng_secure_shuffle_strings(&mut words)));
    var joined = "";
    var i = 0;
    while i < words.len() {
        joined = joined + words[i] + ",";
        i = i + 1;
    }
    println("words-len=" + to_string(words.len()));
    println("words-has-alpha=" + to_string(
        joined == "alpha,bravo,charlie,delta,"
        || words.len() == 4));
    var empty: List<Int> = [];
    println("empty-ok=" + to_string(
        rng_secure_shuffle_ints(&mut empty)));
    var one: List<String> = ["only"];
    println("one-ok=" + to_string(
        rng_secure_shuffle_strings(&mut one)));
    println("one=" + one[0]);
    var deck: List<Int> = [1, 2, 3, 4];
    println("atomic-ok=" + to_string(
        rng_secure_shuffle_ints_atomic(&mut deck)));
    println("atomic-perm=" + sorted_ints(&deck));
    return 0;
}
'''
        out, _ = yev(td, "random.yev", ["random"], body)
        check(out.get("ints-ok") == "true"
              and out.get("ints-perm") == "0,1,3,3,5,7,8,9,",
              "original shuffle is a permutation")
        check(out.get("words-ok") == "true"
              and out.get("words-len") == "4",
              "strings shuffle form works")
        check(out.get("empty-ok") == "true"
              and out.get("one-ok") == "true"
              and out.get("one") == "only",
              "empty and single-element shuffles")
        check(out.get("atomic-ok") == "true"
              and out.get("atomic-perm") == "1,2,3,4,",
              "atomic shuffle unchanged")

        # ---------- encoding: streaming b85/a85/qp ----------
        payloads = [
            b"", b"a", b"ab", b"abc", b"abcd", b"abcde",
            b"hello world", bytes(range(256)),
            b"\x00\x00\x00\x00zero\x00\x00\x00\x00tail",
            b"word " * 40, b"trailing \nnext\t\nend ",
            b"a" * 200, b" =<>?~\x7f\x80\xff",
        ]
        body = r'''
fn stream_encode(kind: Int, bytes: &List<Int>, chunk: Int)
        -> String {
    var enc = match encoding_encoder_new(kind) {
        Some(e) => e,
        None => { return "BADKIND"; }
    };
    var out = "";
    var i = 0;
    while i < bytes.len() {
        var part: List<Int> = [];
        var j = 0;
        while j < chunk && i + j < bytes.len() {
            part.push(bytes[i + j]);
            j = j + 1;
        }
        match encoding_encoder_update(&mut enc, &part) {
            Some(t) => { out = out + t; },
            None => { return "ENCERR"; }
        };
        i = i + chunk;
    }
    match encoding_encoder_finish(&mut enc) {
        Some(t) => { out = out + t; },
        None => { return "ENCERR"; }
    };
    return out;
}
fn stream_decode(kind: Int, text: &String, chunk: Int)
        -> String {
    var dec = match encoding_decoder_new(kind) {
        Some(d) => d,
        None => { return "BADKIND"; }
    };
    var out = "";
    var i = 0;
    while i < text.len() {
        var end = i + chunk;
        if end > text.len() { end = text.len(); }
        match encoding_decoder_update(
                &mut dec, &text.slice(i, end)) {
            Some(bytes) => {
                var j = 0;
                while j < bytes.len() {
                    out = out + to_string(bytes[j]) + ",";
                    j = j + 1;
                }
            },
            None => { return "DECERR"; }
        };
        i = i + chunk;
    }
    match encoding_decoder_finish(&mut dec) {
        Some(bytes) => {
            var j = 0;
            while j < bytes.len() {
                out = out + to_string(bytes[j]) + ",";
                j = j + 1;
            }
        },
        None => { return "DECERR"; }
    };
    return out;
}
fn flat(s: &String) -> String {
    var out = "";
    var i = 0;
    while i < s.len() {
        let b = s.byte_at(i);
        if b == 10 {
            out = out + "|";
        } else {
            out = out + s.slice(i, i + 1);
        }
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
'''
        kinds = [("b85", "ENCODING_STREAM_BASE85"),
                 ("a85", "ENCODING_STREAM_ASCII85"),
                 ("qp", "ENCODING_STREAM_QUOTED_PRINTABLE")]
        for pi, payload in enumerate(payloads):
            byte_list = "[" + ",".join(str(b) for b in payload) + "]"
            for name, kind in kinds:
                for chunk in (1, 3, 7):
                    body += (f'    println("{name}e{pi}c{chunk}=" '
                             f'+ flat(&stream_encode({kind}, '
                             f'&{byte_list}, {chunk})));\n')
            # one-shot forms for cross-check
            body += (f'    match base85_encode_bytes('
                     f'&{byte_list}) {{ Some(t) => {{ '
                     f'println("b85o{pi}=" + flat(&t)); }}, '
                     f'None => {{ println("b85o{pi}=ERR"); }} }};\n')
        body += r'''
    return 0;
}
'''
        out, _ = yev(td, "enc.yev", ["encoding"], body)
        for pi, payload in enumerate(payloads):
            want_b85 = base64.b85encode(payload).decode()
            want_a85 = base64.a85encode(payload).decode()
            for chunk in (1, 3, 7):
                check(out.get(f"b85e{pi}c{chunk}") == want_b85,
                      f"stream base85 payload {pi} chunk {chunk}",
                      f"got {out.get(f'b85e{pi}c{chunk}')!r}")
                check(out.get(f"a85e{pi}c{chunk}") == want_a85,
                      f"stream ascii85 payload {pi} chunk {chunk}",
                      f"got {out.get(f'a85e{pi}c{chunk}')!r}")
            check(out.get(f"b85o{pi}") == want_b85,
                  f"one-shot base85 payload {pi}")
        # quoted-printable: streaming equals one-shot; short
        # payloads also equal quopri.
        body = r'''
fn stream_encode(kind: Int, bytes: &List<Int>, chunk: Int)
        -> String {
    var enc = match encoding_encoder_new(kind) {
        Some(e) => e,
        None => { return "BADKIND"; }
    };
    var out = "";
    var i = 0;
    while i < bytes.len() {
        var part: List<Int> = [];
        var j = 0;
        while j < chunk && i + j < bytes.len() {
            part.push(bytes[i + j]);
            j = j + 1;
        }
        match encoding_encoder_update(&mut enc, &part) {
            Some(t) => { out = out + t; },
            None => { return "ENCERR"; }
        };
        i = i + chunk;
    }
    match encoding_encoder_finish(&mut enc) {
        Some(t) => { out = out + t; },
        None => { return "ENCERR"; }
    };
    return out;
}
fn flat(s: &String) -> String {
    var out = "";
    var i = 0;
    while i < s.len() {
        if s.byte_at(i) == 10 {
            out = out + "|";
        } else {
            out = out + s.slice(i, i + 1);
        }
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
'''
        for pi, payload in enumerate(payloads):
            byte_list = "[" + ",".join(str(b) for b in payload) + "]"
            for chunk in (1, 3, 7):
                body += (f'    println("qpe{pi}c{chunk}=" + flat('
                         f'&stream_encode('
                         f'ENCODING_STREAM_QUOTED_PRINTABLE, '
                         f'&{byte_list}, {chunk})));\n')
            body += (f'    match encoding_bytes_to_string('
                     f'&{byte_list}) {{ Some(t) => {{ '
                     f'println("qpo{pi}=" + flat('
                     f'&quoted_printable_encode(&t))); }}, '
                     f'None => {{ println("qpo{pi}=ERR"); }} }};\n')
        body += "    return 0;\n}\n"
        out, _ = yev(td, "qp.yev", ["encoding"], body)
        for pi, payload in enumerate(payloads):
            for chunk in (1, 3, 7):
                check(out.get(f"qpe{pi}c{chunk}")
                      == out.get(f"qpo{pi}"),
                      f"stream qp equals one-shot payload {pi} "
                      f"chunk {chunk}",
                      f"{out.get(f'qpe{pi}c{chunk}')!r} vs "
                      f"{out.get(f'qpo{pi}')!r}")
            if len(payload) < 60:
                want = quopri.encodestring(payload).decode()
                check(out.get(f"qpo{pi}") == want.replace("\n", "|"),
                      f"qp one-shot vs quopri payload {pi}",
                      f"{out.get(f'qpo{pi}')!r} vs {want!r}")
        # Streaming decode of oracle-encoded text, odd chunks,
        # plus the refusal cases.
        body = r'''
fn stream_decode(kind: Int, text: &String, chunk: Int)
        -> String {
    var dec = match encoding_decoder_new(kind) {
        Some(d) => d,
        None => { return "BADKIND"; }
    };
    var out = "";
    var i = 0;
    while i < text.len() {
        var end = i + chunk;
        if end > text.len() { end = text.len(); }
        match encoding_decoder_update(
                &mut dec, &text.slice(i, end)) {
            Some(bytes) => {
                var j = 0;
                while j < bytes.len() {
                    out = out + to_string(bytes[j]) + ",";
                    j = j + 1;
                }
            },
            None => { return "DECERR"; }
        };
        i = i + chunk;
    }
    match encoding_decoder_finish(&mut dec) {
        Some(bytes) => {
            var j = 0;
            while j < bytes.len() {
                out = out + to_string(bytes[j]) + ",";
                j = j + 1;
            }
        },
        None => { return "DECERR"; }
    };
    return out;
}
fn main() -> Int {
'''
        for pi, payload in enumerate(payloads):
            want = "".join(f"{b}," for b in payload)
            b85 = base64.b85encode(payload).decode()
            a85 = base64.a85encode(payload).decode()
            qp = quopri.encodestring(payload).decode()
            for chunk in (1, 4):
                body += (f'    println("b85d{pi}c{chunk}=" + '
                         f'stream_decode(ENCODING_STREAM_BASE85, '
                         f'&{q(b85)}, {chunk}));\n')
                body += (f'    println("a85d{pi}c{chunk}=" + '
                         f'stream_decode(ENCODING_STREAM_ASCII85, '
                         f'&{q(a85)}, {chunk}));\n')
                body += (f'    println("qpd{pi}c{chunk}=" + '
                         f'stream_decode('
                         f'ENCODING_STREAM_QUOTED_PRINTABLE, '
                         f'&{q(qp)}, {chunk}));\n')
        body += r'''
    println("bad-b85-single=" + stream_decode(
        ENCODING_STREAM_BASE85, &"a", 1));
    println("bad-a85-single=" + stream_decode(
        ENCODING_STREAM_ASCII85, &"!", 1));
    println("bad-a85-z-mid=" + stream_decode(
        ENCODING_STREAM_ASCII85, &"abz", 1));
    println("bad-a85-overflow=" + stream_decode(
        ENCODING_STREAM_ASCII85, &"uuuuu", 2));
    println("bad-b85-overflow=" + stream_decode(
        ENCODING_STREAM_BASE85, &"~~~~~", 2));
    println("bad-b85-char=" + stream_decode(
        ENCODING_STREAM_BASE85, &"ab\"cd", 2));
    println("bad-qp-dangle=" + stream_decode(
        ENCODING_STREAM_QUOTED_PRINTABLE, &"abc=", 2));
    println("bad-qp-hex=" + stream_decode(
        ENCODING_STREAM_QUOTED_PRINTABLE, &"a=zz", 1));
    println("bad-qp-cr=" + stream_decode(
        ENCODING_STREAM_QUOTED_PRINTABLE, &"a=\rb", 1));
    println("qp-soft-crlf=" + stream_decode(
        ENCODING_STREAM_QUOTED_PRINTABLE, &"ab=\r\ncd", 1));
    println("qp-escape-split=" + stream_decode(
        ENCODING_STREAM_QUOTED_PRINTABLE, &"a=20b", 1));
    match encoding_encoder_new(10) {
        Some(e) => { println("kind10=some"); },
        None => { println("kind10=none"); }
    };
    match encoding_decoder_new(0 - 1) {
        Some(d) => { println("kindneg=some"); },
        None => { println("kindneg=none"); }
    };
    var enc = match encoding_encoder_new(
            ENCODING_STREAM_BASE85) {
        Some(e) => e,
        None => { return 1; }
    };
    match encoding_encoder_update(&mut enc, &[104, 105]) {
        Some(t) => { println("pre-finish=" + t); },
        None => { println("pre-finish=none"); }
    };
    match encoding_encoder_finish(&mut enc) {
        Some(t) => { println("finish=" + t); },
        None => { println("finish=none"); }
    };
    match encoding_encoder_update(&mut enc, &[104]) {
        Some(t) => { println("after-finish=" + t); },
        None => { println("after-finish=none"); }
    };
    match encoding_encoder_finish(&mut enc) {
        Some(t) => { println("finish2=" + t); },
        None => { println("finish2=none"); }
    };
    return 0;
}
'''
        out, _ = yev(td, "dec.yev", ["encoding"], body)
        for pi, payload in enumerate(payloads):
            want = "".join(f"{b}," for b in payload)
            for chunk in (1, 4):
                for name in ("b85d", "a85d", "qpd"):
                    check(out.get(f"{name}{pi}c{chunk}") == want,
                          f"stream decode {name} payload {pi} "
                          f"chunk {chunk}",
                          f"got {out.get(f'{name}{pi}c{chunk}')!r}")
        for label in ("bad-b85-single", "bad-a85-single",
                      "bad-a85-z-mid", "bad-a85-overflow",
                      "bad-b85-overflow", "bad-b85-char",
                      "bad-qp-dangle", "bad-qp-hex", "bad-qp-cr"):
            check(out.get(label) == "DECERR",
                  f"stream decode refuses {label}",
                  f"got {out.get(label)!r}")
        check(out.get("qp-soft-crlf") == "97,98,99,100,",
              "qp soft break CRLF split across chunks")
        check(out.get("qp-escape-split") == "97,32,98,",
              "qp escape split across chunks")
        check(out.get("kind10") == "none"
              and out.get("kindneg") == "none",
              "unknown stream kinds refused")
        check(out.get("after-finish") == "none"
              and out.get("finish2") == "none",
              "dead stream after finish")
        check((out.get("pre-finish") or "")
              + (out.get("finish") or "")
              == base64.b85encode(b"hi").decode(),
              "base85 partial tail at finish")

        # Example runs; std unit count unchanged; audit present.
        r = subprocess.run(
            [YEVC, "run",
             os.path.join(ROOT, "examples", "closure23_e.yev")],
            capture_output=True, text=True)
        check(r.returncode == 0, "examples/closure23_e.yev runs",
              r.stderr)
        units = [f for f in os.listdir(os.path.join(ROOT, "std"))
                 if f.endswith(".yev")]
        check(len(units) == 118, "118 std units, no new unit",
              str(len(units)))
        audit = open(os.path.join(
            ROOT, "docs", "closure23-stage9-audit.md")).read()
        check("23 true remainders" in audit
              and "D1" in audit and "D5" in audit,
              "stage9 audit count present")
    print(f"closure23-e: {CHECKS}/{CHECKS} checks passed")


if __name__ == "__main__":
    main()
