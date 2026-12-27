#!/usr/bin/env python3
"""Closure batch 27 track A checks: stage 2 remainders.

Actor panic recovery + brutal_kill (parser desugar,
runtime recover controls, supervision), Markdown emoji
shortcodes (all of Unicode 15.1 plus the GitHub alias
layer), an embedded CommonMark spec-example corpus plus a
harness for the full official suite file, and the TLS
AES S-box / GHASH constant-time source audit with FIPS
197 / SP 800-38D vectors. No new std units. Blocked
tracks untouched; phone proof last.

Run:  python3 scripts/check_closure27_a.py
Env:  YEVC=<yevc binary>
      COMMONMARK_SPEC=<official spec.txt or spec.json>
        When set, the full official suite is parsed and
        run; the embedded corpus always runs. The official
        file is not in this repo and is never downloaded
        by this script.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure27-a"
CHECKS = 0
FAILURES = []


def run(cmd, timeout=120):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    r = subprocess.run(cmd, capture_output=True,
                       text=True, timeout=timeout, env=env)
    return r.returncode, r.stdout, r.stderr


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def build_run(name, src, timeout=60):
    """Compile one YEV program under TMP and run it."""
    d = TMP / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    prog = d / "main.yev"
    prog.write_text(src.replace("__ROOT__", str(ROOT)))
    rc, out, err = run([str(YEVC), "build", str(prog),
                        "-o", str(d / "main")], timeout=300)
    if rc != 0:
        return rc, out, "build: " + err
    return run([str(d / "main")], timeout=timeout)


def expect_lines(name, src, lines, timeout=60):
    rc, out, err = build_run(name, src, timeout)
    got = out.splitlines()
    check(name, rc == 0 and got == lines,
          f"rc={rc} got={got!r} want={lines!r} err={err[-300:]!r}")


# ----------------------------------------------------------------
# Actors: panic recovery and brutal_kill
# ----------------------------------------------------------------

ACTOR_BASIC = r"""
actor Counter {
    count: Int,
    fn inc(self: &mut Self) -> Unit {
        self.count = self.count + 1;
    }
    fn boom(self: &mut Self) -> Unit {
        self.count = self.count + 100;
        panic(&"counter exploded");
    }
    fn divzero(self: &mut Self) -> Unit {
        let z = 0;
        self.count = 10 / z;
    }
    fn spin(self: &mut Self) -> Unit {
        var x = 0;
        while true { x = x + 1; }
        self.count = x;
    }
    fn nap(self: &mut Self) -> Unit { sleep_ms(60000); }
    fn get(self: &Self) -> Int { return self.count; }
}
fn main() -> Int {
    let (c, c_task) = Counter::spawn(8, 0);
    c.inc();
    c.inc();
    println(c.get());
    println(c.failure_message());
    c.boom();
    let st = c_task.join();
    println(st.count);
    println(c.failure_message());
    println(c.is_stopped());
    println(c.inc());
    println(c.brutal_kill());

    let (d, d_task) = Counter::spawn(8, 0);
    d.divzero();
    let st2 = d_task.join();
    println(d.failure_message().len() > 0);
    println(d.is_stopped());

    let (e, e_task) = Counter::spawn(8, 0);
    e.inc();
    println(e.get());
    e.spin();
    sleep_ms(50);
    println(e.brutal_kill());
    let st3 = e_task.join();
    println(st3.count);
    println(e.failure_message());
    println(e.is_stopped());
    println(e.brutal_kill());

    let (f, f_task) = Counter::spawn(8, 0);
    f.nap();
    println(f.brutal_kill());
    let st4 = f_task.join();
    println(f.failure_message());

    let (g, g_task) = Counter::spawn(8, 0);
    println(g.brutal_kill());
    let st5 = g_task.join();
    println(g.failure_message());

    let (h, h_task) = Counter::spawn(8, 0);
    h.inc();
    h.stop();
    let st6 = h_task.join();
    println(st6.count);
    println(h.failure_message());
    println(h.brutal_kill());
    println("survived");
    return 0;
}
"""

ACTOR_ASK_PANIC = r"""
actor Fragile {
    n: Int,
    fn askboom(self: &Self) -> Int { panic(&"ask went bang"); }
    fn get(self: &Self) -> Int { return self.n; }
}
fn main() -> Int {
    let (a, a_task) = Fragile::spawn(8, 0);
    // The in-flight ask wakes and panics in the asker,
    // naming the stopped actor (existing ask semantics).
    println(a.askboom());
    println("unreachable");
    return 0;
}
"""

ACTOR_QUEUED = r"""
import "__ROOT__/std/concurrent.yev";
actor Slow {
    n: Int,
    fn gate(self: &mut Self, g: Channel<Int>) -> Unit {
        g.recv();
        panic(&"gate panic");
    }
    fn inc(self: &mut Self) -> Unit { self.n = self.n + 1; }
    fn get(self: &Self) -> Int { return self.n; }
}
fn main() -> Int {
    let g: Channel<Int> = channel(1);
    let (a, a_task) = Slow::spawn(8, 0);
    a.gate(g);
    a.inc();
    g.send(1);
    let st = a_task.join();
    println(st.n);
    println(a.failure_message());
    println(a.is_stopped());
    println("survived");
    return 0;
}
"""

ACTOR_GENERIC = r"""
actor Box<T> {
    value: T,
    fn set(self: &mut Self, v: T) -> Unit { self.value = v; }
    fn boom(self: &mut Self) -> Unit { panic(&"box boom"); }
    fn get(self: &Self) -> T { return self.value; }
}
fn main() -> Int {
    let (b, b_task) = Box::spawn(8, 41);
    b.set(42);
    println(b.get());
    b.boom();
    let st = b_task.join();
    println(st.value);
    println(b.failure_message());
    println("survived");
    return 0;
}
"""


def check_actors():
    expect_lines("actor panic/brutal_kill basics", ACTOR_BASIC, [
        "2", "", "102", "counter exploded", "true", "false",
        "false", "true", "true", "1", "true", "1", "brutal_kill",
        "true", "false", "true", "brutal_kill", "true",
        "brutal_kill", "1", "", "false", "survived"])
    rc, out, err = build_run("actor-ask-panic", ACTOR_ASK_PANIC)
    check("ask handler panic wakes asker naming actor",
          rc != 0 and "unreachable" not in out
          and "stopped" in (out + err),
          f"rc={rc} out={out!r} err={err[-300:]!r}")
    expect_lines("actor queued tell dropped after panic", ACTOR_QUEUED,
                 ["0", "gate panic", "true", "survived"])
    expect_lines("generic actor panic", ACTOR_GENERIC,
                 ["42", "42", "box boom", "survived"])


# ----------------------------------------------------------------
# Supervision: panic restart, brutal_kill child, GenActor
# ----------------------------------------------------------------

SUPERVISION = r"""
import "__ROOT__/std/supervision.yev";
import "__ROOT__/std/concurrent.yev";

fn main() -> Int {
    // A panicking transient child restarts until the
    // restart intensity is exhausted, then the supervisor
    // gives up -- the process survives throughout.
    let runs: Mutex<Int> = mutex_new(0);
    let config = supervisor_config(
        RestartStrategy::OneForOne, 2, 60000);
    let specs: List<ChildSpec> = [
        child_spec("flaky",
            |token: CancelToken| -> ChildExit {
                mutex_with(runs, |n: Int| -> (Int, Int) {
                    return (n + 1, n + 1);
                });
                panic(&"child exploded");
            },
            RestartType::Transient, 100),
    ];
    match supervisor_start(config, specs) {
        Ok(sup) => {
            let report = supervisor_wait(sup);
            println(report.total_restarts);
            println(report.children[0].restarts);
            println(mutex_peek_int(runs));
        },
        Err(e) => { println("start failed: " + e); },
    };

    // brutal_kill child that ignores its token forever:
    // shutdown returns promptly, not timed out.
    let config2 = supervisor_config(
        RestartStrategy::OneForOne, 0, 60000);
    let specs2: List<ChildSpec> = [
        child_spec_brutal_kill("spinner",
            |token: CancelToken| -> ChildExit {
                var x = 0;
                while true { x = x + 1; }
                return ChildExit::Normal;
            },
            RestartType::Temporary),
    ];
    match supervisor_start(config2, specs2) {
        Ok(sup) => {
            sleep_ms(100);
            let report = supervisor_shutdown(sup);
            println(report.timed_out);
            println(report.children[0].running);
        },
        Err(e) => { println("start2 failed: " + e); },
    };
    println("survived");
    return 0;
}
"""

GEN_ACTOR = r"""
import "__ROOT__/std/supervision.yev";
import "__ROOT__/std/concurrent.yev";

enum Msg { Inc, Boom }
struct GenState { n: Int }

fn main() -> Int {
    // Unsupervised GenActor handler panic -> Failed exit.
    let pair = gen_actor_spawn(16,
        || -> GenState { return GenState { n: 0 }; },
        |state: &mut GenState, msg: Msg| -> ActorFlow {
            match msg {
                Inc => {
                    state.n = state.n + 1;
                    return ActorFlow::Continue;
                },
                Boom => { panic(&"gen boom"); },
            };
        });
    let actor = pair.0;
    let task = pair.1;
    println(gen_actor_tell(actor, Msg::Inc));
    println(gen_actor_tell(actor, Msg::Boom));
    match task.join() {
        Normal => { println("normal"); },
        Failed(reason) => { println(reason); },
    };
    println("survived");
    return 0;
}
"""


def check_supervision():
    expect_lines("supervision panic restart + brutal_kill",
                 SUPERVISION,
                 ["2", "2", "3", "0", "false", "survived"],
                 timeout=90)
    expect_lines("gen actor panic -> Failed", GEN_ACTOR,
                 ["true", "true", "panic: gen boom",
                  "survived"])


# ----------------------------------------------------------------
# Markdown emoji shortcodes
# ----------------------------------------------------------------

EMOJI = r"""
import "__ROOT__/std/markdown.yev";
fn main() -> Int {
    println(md_emoji_count());
    println(md_to_html(&":grinning_face: :+1: :-1: :tada:\n"));
    println(md_to_html(&":waving_hand_medium_skin_tone: :flag_united_states: :flag-us:\n"));
    println(md_to_html(&":moon: :heavy_check_mark: :white_check_mark: :heart:\n"));
    println(md_to_html(&":smiling_face_with_hearts: :melting_face: :face_holding_back_tears:\n"));
    println(md_to_html(&":keycap_hash: :keycap_asterisk: :hundred_points: :100:\n"));
    println(md_to_html(&":pirate_flag: :rainbow_flag: :heart_on_fire:\n"));
    println(md_to_html(&":unknown_xyz: :shipit: :not_an_emoji:\n"));
    println(md_to_html(&"a :rocket: b\n"));
    return 0;
}
"""


def check_emoji():
    expect_lines("emoji shortcodes", EMOJI, [
        "4362",
        "<p>😀 👍 👎 🎉</p>", "",
        "<p>👋🏽 🇺🇸 🇺🇸</p>", "",
        "<p>🌙 ✅ ✅ ❤️</p>", "",
        "<p>🥰 🫠 🥹</p>", "",
        "<p>#️⃣ *️⃣ 💯 💯</p>", "",
        "<p>🏴‍☠️ 🏳️‍🌈 ❤️‍🔥</p>", "",
        "<p>:unknown_xyz: :shipit: :not_an_emoji:</p>", "",
        "<p>a 🚀 b</p>", "",
    ], timeout=120)


# ----------------------------------------------------------------
# TLS AES S-box / GHASH constant-time (source level)
# ----------------------------------------------------------------

CRYPTO = r"""
import "__ROOT__/std/crypto.yev";
fn hex(bs: &List<Int>) -> String {
    var o = "";
    var i = 0;
    while i < bs.len() {
        o += to_string(bs[i]);
        o += ",";
        i += 1;
    }
    return o;
}
fn main() -> Int {
    // Every S-box / inverse S-box byte, branchless path.
    var bad = 0;
    var i = 0;
    while i < 256 {
        if crypto_aes_inv_sbox_byte(crypto_aes_sbox_byte(i)) != i {
            bad += 1;
        }
        i += 1;
    }
    println(bad);
    println(crypto_aes_sbox_byte(0));
    println(crypto_aes_sbox_byte(0x53));
    let key: List<Int> = [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15];
    let pt: List<Int> = [0,17,34,51,68,85,102,119,136,153,170,187,204,221,238,255];
    let ct = match aes_encrypt_block(&key, &pt) {
        Some(v) => v, None => [] };
    println(hex(&ct));
    let back = match aes_decrypt_block(&key, &ct) {
        Some(v) => v, None => [] };
    println(hex(&back));
    let zkey: List<Int> = [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0];
    let nonce: List<Int> = [0,0,0,0,0,0,0,0,0,0,0,0];
    let zpt: List<Int> = [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0];
    let sealed = match aes_gcm_encrypt(&zkey, &nonce, &zpt, &[]) {
        Some(v) => v, None => [] };
    println(hex(&sealed));
    let opened = match aes_gcm_decrypt(&zkey, &nonce, &sealed, &[]) {
        Some(v) => v, None => [9] };
    println(hex(&opened));
    return 0;
}
"""


def check_crypto():
    src = (ROOT / "std" / "crypto.yev").read_text()
    check("aes no secret-indexed sbox lookup",
          "sbox[state" not in src
          and "inv_sbox[state" not in src
          and "sbox[temp" not in src
          and "crypto_aes_sbox_byte" in src
          and "crypto_aes_inv_sbox_byte" in src)
    check("ghash mask-selected accumulation",
          "225 & (0 - lsb)" in src and "v[k] & mask" in src)
    expect_lines("aes/gcm vectors", CRYPTO, [
        "0", "99", "237",
        "105,196,224,216,106,123,4,48,216,205,183,128,112,180,197,90,",
        "0,17,34,51,68,85,102,119,136,153,170,187,204,221,238,255,",
        "3,136,218,206,96,182,163,146,243,40,194,185,113,178,254,120,"
        "171,110,71,212,44,236,19,189,245,58,103,178,18,87,189,223,",
        "0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,",
    ], timeout=120)


# ----------------------------------------------------------------
# CommonMark: embedded spec-example corpus + official harness
# ----------------------------------------------------------------
# Expected HTML is the CommonMark 0.31 spec output with
# YEV's heading id attributes normalized away before
# comparison. Cases where a documented YEV extension
# intentionally differs (GFM bare autolinks, tables,
# strikethrough, task lists, emoji, math, highlight,
# tab expansion) are excluded here and named in
# docs/closure27-a.md.

COMMONMARK_CORPUS = [
    # Thematic breaks
    ("***\n", "<hr />"),
    ("---\n", "<hr />"),
    ("___\n", "<hr />"),
    ("+++\n", "<p>+++</p>"),
    ("===\n", "<p>===</p>"),
    ("--\n", "<p>--</p>"),
    ("**\n", "<p>**</p>"),
    ("***\n---\n___\n", "<hr />\n<hr />\n<hr />"),
    ("+++++++++++++++++++++++++++++++++++++\n",
     "<p>+++++++++++++++++++++++++++++++++++++</p>"),
    ("- - - \n", "<hr />"),
    (" **  * ** * ** * **\n", "<hr />"),
    ("-     -      -      -\n", "<hr />"),
    ("_ _ _ a\n", "<p>_ _ _ a</p>"),
    ("a------\n", "<p>a------</p>"),
    ("---a---\n", "<p>---a---</p>"),
    (" *-*\n", "<p><em>-</em></p>"),
    ("- foo\n***\n- bar\n",
     "<ul>\n<li>foo</li>\n</ul>\n<hr />\n<ul>\n<li>bar</li>\n</ul>"),
    # ATX headings
    ("# foo\n", "<h1>foo</h1>"),
    ("## foo ##\n", "<h2>foo</h2>"),
    ("### foo ###\n", "<h3>foo</h3>"),
    ("#5 bolt\n", "<p>#5 bolt</p>"),
    ("#hashtag\n", "<p>#hashtag</p>"),
    ("\\## foo\n", "<p>## foo</p>"),
    ("# foo *bar* \\*baz\\*\n",
     "<h1>foo <em>bar</em> *baz*</h1>"),
    ("## \n", "<h2></h2>"),
    # Setext headings
    ("Foo *bar*\n=========\n", "<h1>Foo <em>bar</em></h1>"),
    ("Foo *bar*\n---------\n", "<h2>Foo <em>bar</em></h2>"),
    ("Foo *bar\nbaz*\n====\n", "<h1>Foo <em>bar\nbaz</em></h1>"),
    ("Foo\n-------------------------\n\nFoo\n=\n",
     "<h2>Foo</h2>\n<h1>Foo</h1>"),
    ("Foo\n   ---      \n", "<h2>Foo</h2>"),
    ("Foo\n---\nbar\n", "<h2>Foo</h2>\n<p>bar</p>"),
    ("---\nFoo\n---\nBar\n---\nBaz\n",
     "<hr />\n<h2>Foo</h2>\n<h2>Bar</h2>\n<p>Baz</p>"),
    ("\n====\n", "<p>====</p>"),
    ("---\n---\n", "<hr />\n<hr />"),
    ("- foo\n-----\n", "<ul>\n<li>foo</li>\n</ul>\n<hr />"),
    ("    foo\n---\n",
     "<pre><code>foo\n</code></pre>\n<hr />"),
    ("> Foo\n---\n",
     "<blockquote>\n<p>Foo</p>\n</blockquote>\n<hr />"),
    # Indented code
    ("    a simple\n      indented code block\n",
     "<pre><code>a simple\n  indented code block\n</code></pre>"),
    ("  - foo\n\n    bar\n",
     "<ul>\n<li>\n<p>foo</p>\n<p>bar</p>\n</li>\n</ul>"),
    ("    <a/>\n    *hi*\n\n    - one\n",
     "<pre><code>&lt;a/&gt;\n*hi*\n\n- one\n</code></pre>"),
    ("    chunk1\n\n    chunk2\n  \n \n \n    chunk3\n",
     "<pre><code>chunk1\n\nchunk2\n\n\n\nchunk3\n</code></pre>"),
    ("Foo\n    bar\n\n", "<p>Foo\nbar</p>"),
    ("    foo\nbar\n", "<pre><code>foo\n</code></pre>\n<p>bar</p>"),
    ("        foo\n    bar\n",
     "<pre><code>    foo\nbar\n</code></pre>"),
    ("\n    \n    foo\n    \n\n", "<pre><code>foo\n</code></pre>"),
    ("    foo  \n", "<pre><code>foo  \n</code></pre>"),
    # Fenced code
    ("```\n<\n >\n```\n", "<pre><code>&lt;\n &gt;\n</code></pre>"),
    ("~~~\n<\n >\n~~~\n", "<pre><code>&lt;\n &gt;\n</code></pre>"),
    ("``\nfoo\n``\n", "<p><code>foo</code></p>"),
    ("```\naaa\n~~~\n```\n", "<pre><code>aaa\n~~~\n</code></pre>"),
    ("~~~\naaa\n```\n~~~\n", "<pre><code>aaa\n```\n</code></pre>"),
    ("````\naaa\n```\n``````\n", "<pre><code>aaa\n```\n</code></pre>"),
    ("```\n\n  \n```\n", "<pre><code>\n  \n</code></pre>"),
    ("```\n```\n", "<pre><code></code></pre>"),
    (" ```\n aaa\naaa\n```\n",
     "<pre><code>aaa\naaa\n</code></pre>"),
    ("  ```\naaa\n  aaa\naaa\n  ```\n",
     "<pre><code>aaa\naaa\naaa\n</code></pre>"),
    ("    ```\n    aaa\n    ```\n",
     "<pre><code>```\naaa\n```\n</code></pre>"),
    ("```\naaa\n  ```\n", "<pre><code>aaa\n</code></pre>"),
    ("``` ruby\ndef foo(x)\n  return 3\nend\n```\n",
     '<pre><code class="language-ruby">def foo(x)\n'
     "  return 3\nend\n</code></pre>"),
    ("~~~~    ruby startline=3 $%@#$\ndef foo(x)\n"
     "  return 3\nend\n~~~~~~~\n",
     '<pre><code class="language-ruby">def foo(x)\n'
     "  return 3\nend\n</code></pre>"),
    ("``` aa ```\nfoo\n", "<p><code>aa</code>\nfoo</p>"),
    ("~~~ aa ``` ~~~\nfoo\n~~~\n",
     '<pre><code class="language-aa">foo\n</code></pre>'),
    ("```\n``` aaa\n```\n", "<pre><code>``` aaa\n</code></pre>"),
    # HTML blocks
    ("<div>\n*foo*\n\n*bar*\n",
     "<div>\n*foo*\n<p><em>bar</em></p>"),
    ("<div id=\"foo\"\n*hi*\n", "<div id=\"foo\"\n*hi*"),
    ("<div><a href=\"bar\">*foo*</a></div>\n",
     "<div><a href=\"bar\">*foo*</a></div>"),
    ("<!-- Foo\nbar\n   baz -->\nokay\n",
     "<!-- Foo\nbar\n   baz -->\n<p>okay</p>"),
    ("<?php\n  echo '>';\n?>\nokay\n",
     "<?php\n  echo '>';\n?>\n<p>okay</p>"),
    ("<!DOCTYPE html>\n", "<!DOCTYPE html>"),
    ("  <!-- foo -->\n\n    <!-- foo -->\n",
     '  <!-- foo -->\n<pre><code>&lt;!-- foo --&gt;\n</code></pre>'),
    ("Foo\n<div>\nbar\n</div>\n",
     "<p>Foo</p>\n<div>\nbar\n</div>"),
    ("<div>\n\n*Emphasized* text.\n\n</div>\n",
     "<div>\n<p><em>Emphasized</em> text.</p>\n</div>"),
    ("<div>\n*Emphasized* text.\n</div>\n",
     "<div>\n*Emphasized* text.\n</div>"),
    # Link reference definitions
    ("[foo]: /url \"title\"\n\n[foo]\n",
     '<p><a href="/url" title="title">foo</a></p>'),
    ("   [foo]: \n      /url  \n           'the title'  \n\n[foo]\n",
     '<p><a href="/url" title="the title">foo</a></p>'),
    ("[foo]:\n/url\n\n[foo]\n", '<p><a href="/url">foo</a></p>'),
    ("[foo]:\n\n[foo]\n", "<p>[foo]:</p>\n<p>[foo]</p>"),
    ("[foo]: <>\n\n[foo]\n", '<p><a href="">foo</a></p>'),
    ("[foo]\n\n[foo]: url\n", '<p><a href="url">foo</a></p>'),
    ("[foo]\n\n[foo]: first\n[foo]: second\n",
     '<p><a href="first">foo</a></p>'),
    ("[FOO]: /url\n\n[Foo]\n", '<p><a href="/url">Foo</a></p>'),
    ("[foo]: /url\n", ""),
    ("[\nfoo\n]: /url\nbar\n", "<p>bar</p>"),
    ("[foo]: /url \"title\" ok\n",
     '<p>[foo]: /url &quot;title&quot; ok</p>'),
    ("    [foo]: /url \"title\"\n\n[foo]\n",
     "<pre><code>[foo]: /url &quot;title&quot;\n</code></pre>"
     "\n<p>[foo]</p>"),
    ("```\n[foo]: /url\n```\n\n[foo]\n",
     "<pre><code>[foo]: /url\n</code></pre>\n<p>[foo]</p>"),
    ("Foo\n[bar]: /baz\n\n[bar]\n",
     '<p>Foo\n[bar]: /baz</p>\n<p>[bar]</p>'),
    ("[foo]: /foo-url \"foo title\"\n[bar]: /bar-url\n"
     "  \"bar title\"\n[baz]: /baz-url\n\n[foo],\n[bar],\n[baz]\n",
     '<p><a href="/foo-url" title="foo title">foo</a>,\n'
     '<a href="/bar-url" title="bar title">bar</a>,\n'
     '<a href="/baz-url">baz</a></p>'),
    ("> [foo]: /url\n\n[foo]\n",
     '<blockquote>\n</blockquote>\n<p><a href="/url">foo</a></p>'),
    # Paragraphs / blank lines
    ("aaa\n\nbbb\n", "<p>aaa</p>\n<p>bbb</p>"),
    ("aaa\nbbb\n\nccc\nddd\n", "<p>aaa\nbbb</p>\n<p>ccc\nddd</p>"),
    ("aaa\n\n\nbbb\n", "<p>aaa</p>\n<p>bbb</p>"),
    ("  aaa\n bbb\n", "<p>aaa\nbbb</p>"),
    ("aaa\n             bbb\n                                       ccc\n",
     "<p>aaa\nbbb\nccc</p>"),
    ("   aaa\nbbb\n", "<p>aaa\nbbb</p>"),
    ("    aaa\nbbb\n",
     "<pre><code>aaa\n</code></pre>\n<p>bbb</p>"),
    ("\n\naaa\n\n\n# aaa\n\n", "<p>aaa</p>\n<h1>aaa</h1>"),
    # Blockquotes
    ("> # Foo\n> bar\n> baz\n",
     "<blockquote>\n<h1>Foo</h1>\n<p>bar\nbaz</p>\n</blockquote>"),
    ("># Foo\n>bar\n> baz\n",
     "<blockquote>\n<h1>Foo</h1>\n<p>bar\nbaz</p>\n</blockquote>"),
    ("   > # Foo\n   > bar\n > baz\n",
     "<blockquote>\n<h1>Foo</h1>\n<p>bar\nbaz</p>\n</blockquote>"),
    ("    > # Foo\n    > bar\n    > baz\n",
     "<pre><code>&gt; # Foo\n&gt; bar\n&gt; baz\n</code></pre>"),
    ("> # Foo\n> bar\nbaz\n",
     "<blockquote>\n<h1>Foo</h1>\n<p>bar\nbaz</p>\n</blockquote>"),
    ("> bar\nbaz\n> foo\n",
     "<blockquote>\n<p>bar\nbaz\nfoo</p>\n</blockquote>"),
    ("> foo\n---\n",
     "<blockquote>\n<p>foo</p>\n</blockquote>\n<hr />"),
    ("> - foo\n- bar\n",
     "<blockquote>\n<ul>\n<li>foo</li>\n</ul>\n</blockquote>\n"
     "<ul>\n<li>bar</li>\n</ul>"),
    (">     foo\n    bar\n",
     "<blockquote>\n<pre><code>foo\n</code></pre>\n</blockquote>"
     "\n<pre><code>bar\n</code></pre>"),
    ("> ```\nfoo\n```\n",
     '<blockquote>\n<pre><code></code></pre>\n</blockquote>\n<p>foo</p>\n<pre><code></code></pre>'),
    ("> foo\n    - bar\n",
     "<blockquote>\n<p>foo\n- bar</p>\n</blockquote>"),
    (">\n", "<blockquote>\n</blockquote>"),
    ("> \n>  \n> \n", "<blockquote>\n</blockquote>"),
    ("> foo\n\n> bar\n",
     "<blockquote>\n<p>foo</p>\n</blockquote>\n"
     "<blockquote>\n<p>bar</p>\n</blockquote>"),
    ("> foo\n> bar\n",
     "<blockquote>\n<p>foo\nbar</p>\n</blockquote>"),
    ("> foo\n>\n> bar\n",
     "<blockquote>\n<p>foo</p>\n<p>bar</p>\n</blockquote>"),
    ("> foo\n>\nbar\n",
     "<blockquote>\n<p>foo</p>\n</blockquote>\n<p>bar</p>"),
    ("> > > foo\nbar\n",
     "<blockquote>\n<blockquote>\n<blockquote>\n<p>foo\nbar</p>\n"
     "</blockquote>\n</blockquote>\n</blockquote>"),
    (">>> foo\n> bar\n>>baz\n",
     "<blockquote>\n<blockquote>\n<blockquote>\n<p>foo\nbar\n"
     "baz</p>\n</blockquote>\n</blockquote>\n</blockquote>"),
    (">     code\n\n>    not code\n",
     "<blockquote>\n<pre><code>code\n</code></pre>\n</blockquote>"
     "\n<blockquote>\n<p>not code</p>\n</blockquote>"),
    # Lists
    ("- one\n\n two\n", '<ul>\n<li>one</li>\n</ul>\n<p>two</p>'),
    ("- foo\n- bar\n+ baz\n",
     "<ul>\n<li>foo</li>\n<li>bar</li>\n</ul>\n"
     "<ul>\n<li>baz</li>\n</ul>"),
    ("1. foo\n2. bar\n3) baz\n",
     "<ol>\n<li>foo</li>\n<li>bar</li>\n</ol>\n"
     "<ol start=\"3\">\n<li>baz</li>\n</ol>"),
    ("Foo\n- bar\n- baz\n",
     "<p>Foo</p>\n<ul>\n<li>bar</li>\n<li>baz</li>\n</ul>"),
    ("The number of windows in my house is\n"
     "14.  The number of doors is 6.\n",
     "<p>The number of windows in my house is\n"
     "14.  The number of doors is 6.</p>"),
    ("0. ok\n", "<ol start=\"0\">\n<li>ok</li>\n</ol>"),
    ("003. ok\n", "<ol start=\"3\">\n<li>ok</li>\n</ol>"),
    ("-1. not ok\n", "<p>-1. not ok</p>"),
    ("- foo\n\n\n  bar\n",
     "<ul>\n<li>\n<p>foo</p>\n<p>bar</p>\n</li>\n</ul>"),
    ("- foo\n\n- bar\n\n\n- baz\n",
     "<ul>\n<li>\n<p>foo</p>\n</li>\n<li>\n<p>bar</p>\n</li>\n"
     "<li>\n<p>baz</p>\n</li>\n</ul>"),
    ("- foo\n  - bar\n    - baz\n      - boo\n",
     "<ul>\n<li>foo\n<ul>\n<li>bar\n<ul>\n<li>baz\n<ul>\n"
     "<li>boo</li>\n</ul>\n</li>\n</ul>\n</li>\n</ul>\n</li>\n</ul>"),
    ("10) foo\n    - bar\n",
     "<ol start=\"10\">\n<li>foo\n<ul>\n<li>bar</li>\n</ul>\n"
     "</li>\n</ol>"),
    ("- - foo\n",
     "<ul>\n<li>\n<ul>\n<li>foo</li>\n</ul>\n</li>\n</ul>"),
    ("- foo\n-\n- bar\n",
     "<ul>\n<li>foo</li>\n<li></li>\n<li>bar</li>\n</ul>"),
    ("1. foo\n2.\n3. bar\n",
     "<ol>\n<li>foo</li>\n<li></li>\n<li>bar</li>\n</ol>"),
    ("*\n", "<ul>\n<li></li>\n</ul>"),
    ("foo\n*\n\nfoo\n1.\n",
     '<p>foo\n*</p>\n<p>foo\n1.</p>'),
    ("- a\n - b\n  - c\n   - d\n  - e\n - f\n- g\n",
     "<ul>\n<li>a</li>\n<li>b</li>\n<li>c</li>\n<li>d</li>\n"
     "<li>e</li>\n<li>f</li>\n<li>g</li>\n</ul>"),
    ("1. a\n  2. b\n   3. c\n",
     "<ol>\n<li>a</li>\n<li>b</li>\n<li>c</li>\n</ol>"),
    ("- a\n- b\n\n- c\n",
     "<ul>\n<li>\n<p>a</p>\n</li>\n<li>\n<p>b</p>\n</li>\n"
     "<li>\n<p>c</p>\n</li>\n</ul>"),
    ("* a\n*\n\n* c\n",
     "<ul>\n<li>\n<p>a</p>\n</li>\n<li></li>\n"
     "<li>\n<p>c</p>\n</li>\n</ul>"),
    ("- a\n- b\n\n  c\n- d\n",
     "<ul>\n<li>\n<p>a</p>\n</li>\n<li>\n<p>b</p>\n<p>c</p>\n</li>\n"
     "<li>\n<p>d</p>\n</li>\n</ul>"),
    ("- a\n  - b\n\n    c\n- d\n",
     "<ul>\n<li>a\n<ul>\n<li>\n<p>b</p>\n<p>c</p>\n</li>\n</ul>\n"
     "</li>\n<li>d</li>\n</ul>"),
    ("* a\n  > b\n  >\n* c\n",
     "<ul>\n<li>a\n<blockquote>\n<p>b</p>\n</blockquote>\n</li>\n"
     "<li>c</li>\n</ul>"),
    ("- a\n", "<ul>\n<li>a</li>\n</ul>"),
    ("- a\n  - b\n",
     "<ul>\n<li>a\n<ul>\n<li>b</li>\n</ul>\n</li>\n</ul>"),
    ("1. ```\n   foo\n   ```\n\n   bar\n",
     "<ol>\n<li>\n<pre><code>foo\n</code></pre>\n<p>bar</p>\n"
     "</li>\n</ol>"),
    ("* foo\n  * bar\n\n  baz\n",
     '<ul>\n<li>\n<p>foo</p>\n<ul>\n<li>bar</li>\n</ul>\n<p>baz</p>\n</li>\n</ul>'),
    # Backslash escapes / entities
    ("\\!\\\"\\#\\$\\%\\&\\'\\(\\)\\*\\+\\,\\-\\.\\/\\:\\;"
     "\\<\\=\\>\\?\\@\\[\\\\\\]\\^\\_\\`\\{\\|\\}\\~\n",
     "<p>!&quot;#$%&amp;'()*+,-./:;&lt;=&gt;?@[\\]^_`{|}~</p>"),
    ("\\*emphasis*\n", "<p>*emphasis*</p>"),
    ("foo\\\nbar\n", "<p>foo<br />\nbar</p>"),
    ("`` \\[\\` ``\n", "<p><code>\\[\\`</code></p>"),
    ("&nbsp; &amp; &copy; &AElig; &Dcaron;\n"
     "&frac34; &HilbertSpace; &DifferentialD;\n"
     "&ClockwiseContourIntegral; &ngE;\n",
     '<p>\xa0 &amp; © Æ Ď\n¾ ℋ ⅆ\n∲ ≧̸</p>'),
    ("&#35; &#1234; &#992; &#98765432; &#0;\n",
     '<p># Ӓ Ϡ &amp;#98765432; �</p>'),
    ("&#X22; &#XD06; &#xcab;\n", "<p>&quot; ആ ಫ</p>"),
    ("&nbsp &x; &#; &#x;\n&#87654321;\n&#abcdef0;\n"
     "&ThisIsNotDefined; &hi?;\n",
     '<p>&amp;nbsp &amp;x; &amp;#; &amp;#x;\n&amp;#87654321;\n&amp;#abcdef0;\n&amp;ThisIsNotDefined; &amp;hi?;</p>'),
    ("&copy\n", "<p>&amp;copy</p>"),
    ("&MadeUpEntity;\n", "<p>&amp;MadeUpEntity;</p>"),
    ("[foo](/f&ouml;&ouml; \"f&ouml;&ouml;\")\n",
     '<p><a href="/f%C3%B6%C3%B6" title="föö">foo</a></p>'),
    ("`f&ouml;`\n", "<p><code>f&amp;ouml;</code></p>"),
    # Code spans
    ("`foo`\n", "<p><code>foo</code></p>"),
    ("`` foo ` bar ``\n", "<p><code>foo ` bar</code></p>"),
    ("` `` `\n", "<p><code>``</code></p>"),
    ("`  ``  `\n", "<p><code> `` </code></p>"),
    ("` a`\n", "<p><code> a</code></p>"),
    ("` b `\n", "<p><code>b</code></p>"),
    ("``\nfoo\nbar  \nbaz\n``\n",
     '<p><code>foo bar   baz</code></p>'),
    ("``\nfoo \n``\n", '<p><code>foo </code></p>'),
    ("`foo   bar\n  baz`\n", "<p><code>foo   bar baz</code></p>"),
    ("`foo\\`bar`\n", "<p><code>foo\\</code>bar`</p>"),
    ("``foo`bar``\n", "<p><code>foo`bar</code></p>"),
    ("*foo`*`\n", "<p>*foo<code>*</code></p>"),
    ("[not a `link](/foo`)\n",
     "<p>[not a <code>link](/foo</code>)</p>"),
    ("`<a href=\"`\">`\n",
     "<p><code>&lt;a href=&quot;</code>&quot;&gt;`</p>"),
    # Emphasis
    ("*foo bar*\n", "<p><em>foo bar</em></p>"),
    ("a * foo bar*\n", "<p>a * foo bar*</p>"),
    ("a*\"foo\"*\n", "<p>a*&quot;foo&quot;*</p>"),
    ("* a *\n", "<ul>\n<li>a *</li>\n</ul>"),
    ("foo*bar*\n", "<p>foo<em>bar</em></p>"),
    ("5*6*78\n", "<p>5<em>6</em>78</p>"),
    ("_foo bar_\n", "<p><em>foo bar</em></p>"),
    ("_ foo bar_\n", "<p>_ foo bar_</p>"),
    ("foo_bar_\n", "<p>foo_bar_</p>"),
    ("5_6_78\n", "<p>5_6_78</p>"),
    ("aa_\"bb\"_cc\n", "<p>aa_&quot;bb&quot;_cc</p>"),
    ("foo-_(bar)_\n", "<p>foo-<em>(bar)</em></p>"),
    ("_foo*\n", "<p>_foo*</p>"),
    ("*foo bar *\n", "<p>*foo bar *</p>"),
    ("*(*foo*)\n", "<p>*(<em>foo</em>)</p>"),
    ("*(*foo*)*\n", "<p><em>(<em>foo</em>)</em></p>"),
    ("*foo*bar\n", "<p><em>foo</em>bar</p>"),
    ("_foo bar _\n", "<p>_foo bar _</p>"),
    ("_(_foo_)\n", "<p>_(<em>foo</em>)</p>"),
    ("_(_foo_)_ \n", "<p><em>(<em>foo</em>)</em></p>"),
    ("_foo_bar\n", "<p>_foo_bar</p>"),
    ("_foo_bar_baz_\n", "<p><em>foo_bar_baz</em></p>"),
    ("_(bar)_.\n", "<p><em>(bar)</em>.</p>"),
    ("**foo bar**\n", "<p><strong>foo bar</strong></p>"),
    ("** foo bar**\n", "<p>** foo bar**</p>"),
    ("foo**bar**\n", "<p>foo<strong>bar</strong></p>"),
    ("__foo bar__\n", "<p><strong>foo bar</strong></p>"),
    ("__ foo bar__\n", "<p>__ foo bar__</p>"),
    ("foo__bar__\n", "<p>foo__bar__</p>"),
    ("5__6__78\n", "<p>5__6__78</p>"),
    ("__foo, __bar__, baz__\n",
     "<p><strong>foo, <strong>bar</strong>, baz</strong></p>"),
    ("foo-__(bar)__\n", "<p>foo-<strong>(bar)</strong></p>"),
    ("**foo bar **\n", "<p>**foo bar **</p>"),
    ("**(**foo**)\n", "<p>**(<strong>foo</strong>)</p>"),
    ("*(**foo**)*\n", "<p><em>(<strong>foo</strong>)</em></p>"),
    ("**foo**bar\n", "<p><strong>foo</strong>bar</p>"),
    ("__foo bar __\n", "<p>__foo bar __</p>"),
    ("__(__foo__)\n", "<p>__(<strong>foo</strong>)</p>"),
    ("*(__foo__)*\n", "<p><em>(<strong>foo</strong>)</em></p>"),
    ("__foo__bar\n", "<p>__foo__bar</p>"),
    ("__foo__bar__baz__\n",
     "<p><strong>foo__bar__baz</strong></p>"),
    ("__(bar)__.\n", "<p><strong>(bar)</strong>.</p>"),
    ("*foo [bar](/url)*\n",
     '<p><em>foo <a href="/url">bar</a></em></p>'),
    ("*foo\nbar*\n", "<p><em>foo\nbar</em></p>"),
    ("_foo __bar__ baz_\n",
     "<p><em>foo <strong>bar</strong> baz</em></p>"),
    ("_foo _bar_ baz_\n",
     "<p><em>foo <em>bar</em> baz</em></p>"),
    ("__foo_ bar_\n", "<p><em><em>foo</em> bar</em></p>"),
    ("*foo *bar**\n", "<p><em>foo <em>bar</em></em></p>"),
    ("*foo **bar** baz*\n",
     "<p><em>foo <strong>bar</strong> baz</em></p>"),
    ("*foo**bar**baz*\n",
     "<p><em>foo<strong>bar</strong>baz</em></p>"),
    ("***foo** bar*\n",
     "<p><em><strong>foo</strong> bar</em></p>"),
    ("*foo **bar***\n",
     "<p><em>foo <strong>bar</strong></em></p>"),
    ("*foo**bar***\n",
     "<p><em>foo<strong>bar</strong></em></p>"),
    ("foo***bar***baz\n",
     "<p>foo<em><strong>bar</strong></em>baz</p>"),
    ("foo******bar*********baz\n",
     "<p>foo<strong><strong><strong>bar</strong></strong>"
     "</strong>***baz</p>"),
    ("*foo **bar *baz* bim** bop*\n",
     "<p><em>foo <strong>bar <em>baz</em> bim</strong> "
     "bop</em></p>"),
    ("*foo [*bar*](/url)*\n",
     '<p><em>foo <a href="/url"><em>bar</em></a></em></p>'),
    ("** is not an empty emphasis\n",
     "<p>** is not an empty emphasis</p>"),
    ("**** is not an empty strong emphasis\n",
     "<p>**** is not an empty strong emphasis</p>"),
    ("**foo **bar baz**\n",
     "<p>**foo <strong>bar baz</strong></p>"),
    ("**foo**bar**baz**\n",
     "<p><strong>foo</strong>bar<strong>baz</strong></p>"),
    ("*foo *bar baz*\n", "<p>*foo <em>bar baz</em></p>"),
    ("*foo*bar*baz*\n", "<p><em>foo</em>bar<em>baz</em></p>"),
    ("*[bar*](/url)\n", '<p>*<a href="/url">bar*</a></p>'),
    ("***foo***\n", "<p><em><strong>foo</strong></em></p>"),
    ("_____foo_____\n",
     "<p><em><strong><strong>foo</strong></strong></em></p>"),
    ("*foo _bar* baz_\n", "<p><em>foo _bar</em> baz_</p>"),
    ("**<a href=\"**\">\n", '<p>**<a href="**"></p>'),
    ("__<a href=\"__\">\n", '<p>__<a href="__"></p>'),
    ("*a `*`*\n", "<p><em>a <code>*</code></em></p>"),
    ("_a `_`_\n", "<p><em>a <code>_</code></em></p>"),
    # Links
    ("[link](/uri \"title\")\n",
     '<p><a href="/uri" title="title">link</a></p>'),
    ("[link](/uri)\n", '<p><a href="/uri">link</a></p>'),
    ("[link]()\n", '<p><a href="">link</a></p>'),
    ("[link](<>)\n", '<p><a href="">link</a></p>'),
    ("[link](/my uri)\n", "<p>[link](/my uri)</p>"),
    ("[link](</my uri>)\n", '<p><a href="/my%20uri">link</a></p>'),
    ("[link](foo\nbar)\n", "<p>[link](foo\nbar)</p>"),
    ("[a](<b)c>)\n", '<p><a href="b)c">a</a></p>'),
    ("[link](\\(foo\\))\n", '<p><a href="(foo)">link</a></p>'),
    ("[link]((foo)and(bar))\n",
     '<p><a href="(foo)and(bar)">link</a></p>'),
    ("[link](foo(and(bar)))\n",
     '<p><a href="foo(and(bar))">link</a></p>'),
    ("[link](foo\\(and\\(bar\\))\n",
     '<p><a href="foo(and(bar)">link</a></p>'),
    ("[link](<foo(and(bar)>)\n",
     '<p><a href="foo(and(bar)">link</a></p>'),
    ("[link](foo\\)\\:)\n", '<p><a href="foo):">link</a></p>'),
    ("[link](#fragment)\n", '<p><a href="#fragment">link</a></p>'),
    ("[link](http://example.com#fragment)\n",
     '<p><a href="http://example.com#fragment">link</a></p>'),
    ("[link](foo\\bar)\n", '<p><a href="foo%5Cbar">link</a></p>'),
    ("[link](foo%20b&auml;)\n",
     '<p><a href="foo%20b%C3%A4">link</a></p>'),
    ("[link](\"title\")\n", '<p><a href="%22title%22">link</a></p>'),
    ("[link](/url 'title')\n",
     '<p><a href="/url" title="title">link</a></p>'),
    ("[link](/url (title))\n",
     '<p><a href="/url" title="title">link</a></p>'),
    ("[link](/url \"title \\\"&\")\"\n",
     '<p><a href="/url" title="title &quot;&amp;">link</a>'
     '&quot;</p>'),
    ("[link](/url \"title \"and\" title\")\n",
     '<p>[link](/url &quot;title &quot;and&quot; '
     'title&quot;)</p>'),
    ("[link](/url 'title \"and\" title')\n",
     '<p><a href="/url" title="title &quot;and&quot; title">'
     "link</a></p>"),
    ("   [link](/url\n  \"title\")  \n",
     '<p><a href="/url" title="title">link</a></p>'),
    ("[link] (/uri)\n", "<p>[link] (/uri)</p>"),
    ("[link [foo [bar]]](/uri)\n",
     '<p><a href="/uri">link [foo [bar]]</a></p>'),
    ("[link] bar](/uri)\n", "<p>[link] bar](/uri)</p>"),
    ("[link [bar](/uri)\n",
     '<p>[link <a href="/uri">bar</a></p>'),
    ("[link \\[bar](/uri)\n",
     '<p><a href="/uri">link [bar</a></p>'),
    ("[link *foo **bar** `#`*](/uri)\n",
     '<p><a href="/uri">link <em>foo <strong>bar</strong> '
     "<code>#</code></em></a></p>"),
    ("[![moon](moon.jpg)](/uri)\n",
     '<p><a href="/uri"><img src="moon.jpg" alt="moon" />'
     "</a></p>"),
    ("[foo [bar](/uri)](/uri)\n",
     '<p>[foo <a href="/uri">bar</a>](/uri)</p>'),
    ("*[foo*](/uri)\n", '<p>*<a href="/uri">foo*</a></p>'),
    ("[foo *bar](baz*)\n",
     '<p><a href="baz*">foo *bar</a></p>'),
    ("[foo ![bar](baz)](/uri)\n",
     '<p><a href="/uri">foo <img src="baz" alt="bar" />'
     "</a></p>"),
    # Reference links
    ("[foo][bar]\n\n[bar]: /url \"title\"\n",
     '<p><a href="/url" title="title">foo</a></p>'),
    ("[foo] [bar]\n\n[bar]: /url \"title\"\n",
     '<p>[foo] <a href="/url" title="title">bar</a></p>'),
    ("[foo]\n[bar]\n\n[bar]: /url \"title\"\n",
     '<p>[foo]\n<a href="/url" title="title">bar</a></p>'),
    ("[foo][bar][baz]\n\n[baz]: /url\n",
     '<p>[foo]<a href="/url">bar</a></p>'),
    ("[foo][bar][baz]\n\n[baz]: /url1\n[bar]: /url2\n",
     '<p><a href="/url2">foo</a><a href="/url1">baz</a></p>'),
    ("[foo]\n\n[foo]: /url \"title\"\n",
     '<p><a href="/url" title="title">foo</a></p>'),
    ("[*foo* bar][]\n\n[*foo* bar]: /url \"title\"\n",
     '<p><a href="/url" title="title"><em>foo</em> bar</a></p>'),
    ("[*foo* bar]\n\n[*foo* bar]: /url \"title\"\n",
     '<p><a href="/url" title="title"><em>foo</em> bar</a></p>'),
    ("[foo] []\n\n[foo]: /url \"title\"\n",
     '<p><a href="/url" title="title">foo</a> []</p>'),
    ("[foo]\n\n[foo]: /url \"title\"\n",
     '<p><a href="/url" title="title">foo</a></p>'),
    ("[[*foo* bar]]\n\n[*foo* bar]: /url \"title\"\n",
     '<p>[<a href="/url" title="title"><em>foo</em> bar</a>]</p>'),
    ("[[bar [foo]\n\n[foo]: /url\n",
     '<p>[[bar <a href="/url">foo</a></p>'),
    ("[Foo]\n\n[foo]: /url \"title\"\n",
     '<p><a href="/url" title="title">Foo</a></p>'),
    ("[foo][]\n\n[foo]: /url \"title\"\n",
     '<p><a href="/url" title="title">foo</a></p>'),
    # Images
    ("![foo](/url \"title\")\n",
     '<p><img src="/url" alt="foo" title="title" /></p>'),
    ("![foo *bar*]\n\n[foo *bar*]: train.jpg \"train & tracks\"\n",
     '<p><img src="train.jpg" alt="foo bar" '
     'title="train &amp; tracks" /></p>'),
    ("![foo ![bar](/url)](/url2)\n",
     '<p><img src="/url2" alt="foo bar" /></p>'),
    ("![foo [bar](/url)](/url2)\n",
     '<p><img src="/url2" alt="foo bar" /></p>'),
    ("![foo *bar*][foobar]\n\n[FOOBAR]: train.jpg "
     "\"train & tracks\"\n",
     '<p><img src="train.jpg" alt="foo bar" '
     'title="train &amp; tracks" /></p>'),
    ("![foo](train.jpg)\n",
     '<p><img src="train.jpg" alt="foo" /></p>'),
    ("My ![foo bar](/path/to/train.jpg  \"title\"   )\n",
     '<p>My <img src="/path/to/train.jpg" alt="foo bar" '
     'title="title" /></p>'),
    ("![foo](<url>)\n", '<p><img src="url" alt="foo" /></p>'),
    ("![](/url)\n", '<p><img src="/url" alt="" /></p>'),
    ("![foo][bar]\n\n[bar]: /url\n",
     '<p><img src="/url" alt="foo" /></p>'),
    ("![foo][]\n\n[foo]: /url \"title\"\n",
     '<p><img src="/url" alt="foo" title="title" /></p>'),
    ("![*foo* bar][]\n\n[*foo* bar]: /url \"title\"\n",
     '<p><img src="/url" alt="foo bar" title="title" /></p>'),
    ("![Foo][]\n\n[foo]: /url \"title\"\n",
     '<p><img src="/url" alt="Foo" title="title" /></p>'),
    ("![foo]\n\n[foo]: /url \"title\"\n",
     '<p><img src="/url" alt="foo" title="title" /></p>'),
    ("!\\[foo]\n\n[foo]: /url \"title\"\n", "<p>![foo]</p>"),
    # Autolinks
    ("<http://foo.bar.baz>\n",
     '<p><a href="http://foo.bar.baz">http://foo.bar.baz</a></p>'),
    ("<http://foo.bar.baz/test?q=hello&id=22&boolean>\n",
     '<p><a href="http://foo.bar.baz/test?q=hello&amp;id=22'
     '&amp;boolean">http://foo.bar.baz/test?q=hello&amp;id=22'
     "&amp;boolean</a></p>"),
    ("<irc://foo.bar:2233/baz>\n",
     '<p><a href="irc://foo.bar:2233/baz">'
     "irc://foo.bar:2233/baz</a></p>"),
    ("<MAILTO:FOO@BAR.BAZ>\n",
     '<p><a href="MAILTO:FOO@BAR.BAZ">MAILTO:FOO@BAR.BAZ</a></p>'),
    ("<a+b+c:d>\n", '<p><a href="a+b+c:d">a+b+c:d</a></p>'),
    ("<made-up-scheme://foo,bar>\n",
     '<p><a href="made-up-scheme://foo,bar">'
     "made-up-scheme://foo,bar</a></p>"),
    ("<http://../>\n",
     '<p><a href="http://../">http://../</a></p>'),
    ("<localhost:5001/foo>\n",
     '<p><a href="localhost:5001/foo">localhost:5001/foo</a></p>'),
    ("<http://foo.bar/baz bin>\n",
     "<p>&lt;http://foo.bar/baz bin&gt;</p>"),
    ("<foo@bar.example.com>\n",
     '<p><a href="mailto:foo@bar.example.com">'
     "foo@bar.example.com</a></p>"),
    ("<foo+special@Bar.baz-bar0.com>\n",
     '<p><a href="mailto:foo+special@Bar.baz-bar0.com">'
     "foo+special@Bar.baz-bar0.com</a></p>"),
    ("<>\n", "<p>&lt;&gt;</p>"),
    ("<m:abc>\n", "<p>&lt;m:abc&gt;</p>"),
    ("<foo.bar.baz>\n", "<p>&lt;foo.bar.baz&gt;</p>"),
    # Raw HTML
    ("<a><bab><c2c>\n", "<p><a><bab><c2c></p>"),
    ("<a/><b2/>\n", "<p><a/><b2/></p>"),
    ("<a  /><b2\ndata=\"foo\" >\n",
     "<p><a  /><b2\ndata=\"foo\" ></p>"),
    ("Foo <responsive-image src=\"foo.jpg\" />\n",
     "<p>Foo <responsive-image src=\"foo.jpg\" /></p>"),
    ("<33> <__>\n", "<p>&lt;33&gt; &lt;__&gt;</p>"),
    ("<a h*#ref=\"hi\">\n", "<p>&lt;a h*#ref=&quot;hi&quot;&gt;</p>"),
    ("</a></foo >\n", "<p></a></foo ></p>"),
    ("</a href=\"foo\">\n", "<p>&lt;/a href=&quot;foo&quot;&gt;</p>"),
    ("foo <!-- this is a\ncomment - with hyphen -->\n",
     "<p>foo <!-- this is a\ncomment - with hyphen --></p>"),
    ("foo <?php echo $a; ?>\n", "<p>foo <?php echo $a; ?></p>"),
    ("foo <!ELEMENT br EMPTY>\n",
     "<p>foo <!ELEMENT br EMPTY></p>"),
    ("foo <![CDATA[>&<]]>\n", "<p>foo <![CDATA[>&<]]></p>"),
    # Hard / soft breaks, text
    ("foo  \nbaz\n", "<p>foo<br />\nbaz</p>"),
    ("foo\\\nbaz\n", "<p>foo<br />\nbaz</p>"),
    ("foo       \nbaz\n", "<p>foo<br />\nbaz</p>"),
    ("foo  \n     bar\n", "<p>foo<br />\nbar</p>"),
    ("*foo  \nbar*\n", "<p><em>foo<br />\nbar</em></p>"),
    ("`code  \nspan`\n", '<p><code>code   span</code></p>'),
    ("foo\\\n", "<p>foo\\</p>"),
    ("foo  \n", "<p>foo</p>"),
    ("### foo\\\n", "<h3>foo\\</h3>"),
    ("### foo  \n", "<h3>foo</h3>"),
    ("foo\nbaz\n", "<p>foo\nbaz</p>"),
    ("foo \n baz\n", "<p>foo\nbaz</p>"),
    ("hello $.;'there\n", "<p>hello $.;'there</p>"),
    ("Multiple     spaces\n", "<p>Multiple     spaces</p>"),
]


def normalize_html(html):
    html = re.sub(r'<h([1-6]) id="[^"]*"', r"<h\1", html)
    return html.strip("\n")


def render_cases(cases):
    """Render markdown cases in one compiled program."""
    lines = [f'import "{ROOT}/std/markdown.yev";',
             "fn main() -> Int {"]
    for md, _ in cases:
        lit = json.dumps(md, ensure_ascii=False)
        lines.append(f"    println(md_to_html(&{lit}));")
        lines.append('    println("@@@CASE@@@");')
    lines.append("    return 0;")
    lines.append("}")
    rc, out, err = build_run("commonmark", "\n".join(lines),
                             timeout=180)
    if rc != 0:
        return None, err
    parts = out.split("@@@CASE@@@\n")
    return [normalize_html(p) for p in parts[:len(cases)]], ""


def check_commonmark():
    got, err = render_cases(COMMONMARK_CORPUS)
    if got is None:
        check("commonmark corpus renders", False, err[-400:])
        return
    # Batch 28 closed the named differences that were
    # here (list looseness propagation, [foo][bar][baz]
    # precedence): the embedded corpus now passes in
    # full, and the official suite is in
    # scripts/check_closure28_a.py (651/652, sole diff
    # the GFM bare-autolink extension, example 611).
    known_diffs = set()
    bad = []
    known = 0
    for i, ((md, want), actual) in enumerate(
            zip(COMMONMARK_CORPUS, got)):
        if actual != normalize_html(want):
            if md in known_diffs:
                known += 1
            else:
                bad.append(i)
                print(f"  corpus[{i}] md={md!r}\n"
                      f"    want={want!r}\n"
                      f"    got ={actual!r}")
    check(f"commonmark embedded corpus "
          f"({len(COMMONMARK_CORPUS) - len(bad) - known}/"
          f"{len(COMMONMARK_CORPUS)}, {known} named diffs)",
          not bad and known == len(known_diffs),
          f"failing indexes {bad[:20]} known={known}")
    spec = os.environ.get("COMMONMARK_SPEC")
    if not spec:
        print("[skip] official CommonMark suite file not "
              "supplied (COMMONMARK_SPEC); embedded corpus "
              "only -- named tail in docs/closure27-a.md")
        return
    cases = load_official_spec(Path(spec))
    got, err = render_cases(cases)
    if got is None:
        check("official commonmark suite renders", False,
              err[-400:])
        return
    passed = sum(1 for (_, want), actual in zip(cases, got)
                 if actual == normalize_html(want))
    print(f"official CommonMark suite: {passed}/"
          f"{len(cases)} examples pass")
    # Batch 28: 651/652, sole diff example 611 (GFM
    # bare-autolink extension).
    check("official commonmark suite",
          passed == len(cases) - 1,
          f"{passed}/{len(cases)}")


def load_official_spec(path):
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        data = json.loads(text)
        return [(d["markdown"], d["html"]) for d in data]
    cases = []
    pattern = re.compile(
        r"^`{32} example\n(.*?)^\.\n(.*?)^`{32}\s*$",
        re.M | re.S)
    for m in pattern.finditer(text):
        md = m.group(1).replace("→", "\t")
        html = m.group(2).replace("→", "\t")
        cases.append((md, html))
    return cases


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build first")
        return 2
    check_actors()
    check_supervision()
    check_emoji()
    check_crypto()
    check_commonmark()
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
