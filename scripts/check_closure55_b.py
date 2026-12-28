#!/usr/bin/env python3
"""Closure55-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-54
(gfx/mobile_ui text; glob/ini/validation/url/datetime/
markdown; observability/animation/resource/audio/vision/
ai; websocket/zip/http/smtp/json; server/random/testkit/
proptest/graphics3d/ml; geo/regex_bytes/bluetooth_nfc/
video; csv/toml/yaml/xml/encoding/decimal/diff/template/
time/sort/text/localization/mqtt/math): accessibility,
collections, compiler_runtime, concurrent, debugger,
generator, hot_reload, state, sort_parallel and the
retry-backoff family (net/mqtt5/cloud/dns/mobile/
supervision), checked against Python oracles (range,
saturating product, heapq/LRU order) and the units' own
documented contracts. Each candidate was verified in
code and by running it before any fix. Additions only,
no new units:

1. accessibility: a11y_scrub_text computed its lowercase
   search view once per key, so after the first
   replacement the indices no longer matched the rebuilt
   text and every later secret leaked (whenever the
   first value was not exactly "***" long); a 16-round
   cap leaked the 17th occurrence; and
   "Authorization: Bearer <token>" scrubbed only the
   word Bearer, leaving the token to be spoken.
2. collections: collections_mul_saturating(INT_MIN, 1)
   trapped (INT_MIN / -1 in its own guard), so
   list_product_int([INT_MIN, 1]) died while
   [1, INT_MIN] worked.
3. compiler_runtime: crt_cancel_subtree capped
   propagation at 64 rounds, so a deeper chain listed
   child-first was only partly cancelled and the rest
   stayed schedulable under a cancelled ancestor.
4. concurrent: atomic_int_fetch_sub negated its delta,
   so fetch_sub(INT_MIN) trapped even when the result
   is representable (-1 - INT_MIN = INT_MAX).
5. generator: gen_async_range stepped past the end
   without an overflow guard, trapping the producer
   (and program) for ranges ending near INT_MAX/INT_MIN
   with a larger step.
6. hot_reload: hr_parse_uint overflowed on a malformed
   snapshot with a huge digit run instead of rejecting
   it as a bad snapshot.
7. debugger: dbg_parse_int trapped on long digit runs
   and on "-9223372036854775808"; dbg_format_float
   trapped in toInt for NaN, infinity and large finite
   values, so watching such a float killed the program.
8. backoff family (net/mqtt5/cloud/dns/mobile/
   supervision): doubling past the cap trapped when
   base was large and cap was INT_MAX (2^62 -> INT_MAX),
   delay+jitter and jitter bound+1 overflowed at
   INT_MAX, mqtt5/dns looped `attempt` times for a zero
   base (hang), and supervision's restart due time
   could overflow. All saturate now; ordinary values
   are unchanged.
9. navigation: no code defect -- snapshot restore
   revalidates entries against the route table by
   design, but tests/deepen_eng restored into a
   route-less navigator and had failed 5 checks since
   that hardening; the test now re-registers routes
   (the process-death flow) and passes 166/166.

Checks: fixes present in source, 118 std units with
example + doc page each, and a probe program exercising
each fix (plus heap/priority-queue/LRU/deque/state/
sort_parallel behaviour found correct) compiles and
prints the exact expected output (yevc in target/,
../yev/target/, or PATH; static checks still run
without it).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def has(path, *needles):
    text = (ROOT / path).read_text()
    return all(n in text for n in needles)


check("a11y scrub recomputes view, no round cap, auth scheme",
      has("std/accessibility.yev", "closure55-b",
          "fn a11y_scrub_auth_scheme")
      and "rounds < 16" not in
      (ROOT / "std/accessibility.yev").read_text())
check("collections mul INT_MIN*1",
      has("std/collections.yev",
          "closure55-b: INT_MIN * 1 is exact"))
check("crt cancel subtree depth",
      has("std/compiler_runtime.yev",
          "rounds <= tasks.len()"))
check("atomic fetch_sub direct",
      has("std/concurrent.yev",
          "closure55-b: subtract directly")
      and "atomic_int_fetch_add(a, 0 - delta)" not in
      (ROOT / "std/concurrent.yev").read_text())
check("gen async range overflow guard",
      has("std/generator.yev",
          "closure55-b: stop instead of"))
check("hot_reload uint overflow guard",
      has("std/hot_reload.yev",
          "closure55-b: a malformed snapshot"))
check("debugger parse/format guards",
      has("std/debugger.yev", "accumulate negatively",
          'return "NaN";', 'return "Infinity";'))
for unit in ("net", "mqtt5", "cloud", "dns", "mobile",
             "supervision"):
    check("backoff saturation in " + unit,
          has("std/%s.yev" % unit, "closure55-b"))

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/accessibility.yev";
import "{root}/std/collections.yev";
import "{root}/std/compiler_runtime.yev";
import "{root}/std/concurrent.yev";
import "{root}/std/debugger.yev";
import "{root}/std/generator.yev";
import "{root}/std/hot_reload.yev";
import "{root}/std/net.yev";
import "{root}/std/mqtt5.yev";
import "{root}/std/cloud.yev";
import "{root}/std/dns.yev";
import "{root}/std/mobile.yev";
import "{root}/std/state.yev";
import "{root}/std/sort_parallel.yev";
import "{root}/std/navigation.yev";
fn contains(s: &String, needle: &String) -> Bool {{
    var i = 0;
    while i + needle.len() <= s.len() {{
        if s.slice(i, i + needle.len()) == needle {{
            return true;
        }}
        i = i + 1;
    }}
    return false;
}}
fn main() -> Int {{
    let minv = 0 - 9223372036854775807 - 1;
    let maxv = 9223372036854775807;
    let a = a11y_scrub_text(
        &"password=longsecretvalue password=secondsecret end");
    println("scrub2_len=" + to_string(a.len())
        + " leak1=" + to_string(contains(&a, &"longsecretvalue"))
        + " leak2=" + to_string(contains(&a, &"secondsecret")));
    var many = "";
    var i = 0;
    while i < 20 {{
        if i > 0 {{ many = many + " "; }}
        many = many + "password=v" + to_string(i) + "x";
        i = i + 1;
    }}
    let b = a11y_scrub_text(&many);
    println("scrub20_len=" + to_string(b.len())
        + " leak19=" + to_string(contains(&b, &"v19x"))
        + " leak16=" + to_string(contains(&b, &"v16x")));
    let c = a11y_scrub_text(
        &"Authorization: Bearer abcdefghij end");
    println("scrub_bearer_len=" + to_string(c.len())
        + " leak=" + to_string(contains(&c, &"abcdefghij")));
    let d = a11y_scrub_text(&"basic dXNlcjpwYXNz end");
    println("scrub_basic_len=" + to_string(d.len())
        + " leak=" + to_string(contains(&d, &"dXNlcjpwYXNz")));
    let e = a11y_scrub_text(&"the bearer of news");
    println("scrub_bearer_word_len=" + to_string(e.len()));
    println("mul_min_1="
        + to_string(collections_mul_saturating(minv, 1)));
    println("mul_1_min="
        + to_string(collections_mul_saturating(1, minv)));
    println("mul_min_neg1="
        + to_string(collections_mul_saturating(minv, 0 - 1)));
    println("product_min_1="
        + to_string(list_product_int(&[minv, 1])));
    println("product_plain="
        + to_string(list_product_int(&[2, 3, 0 - 4])));
    var tasks: List<CrtTask> = [];
    i = 100;
    while i >= 1 {{
        tasks.push(CrtTask {{ id: i, priority: 0,
            deadline_ms: 0, waited_ms: 0, parent: i - 1,
            cancelled: false, done: false }});
        i = i - 1;
    }}
    println("crt_changed="
        + to_string(crt_cancel_subtree(&mut tasks, 1))
        + " next=" + to_string(crt_schedule_next(&tasks, 0)));
    var atom = atomic_int_new(0 - 1);
    println("fetch_sub_min_prev="
        + to_string(atomic_int_fetch_sub(atom, minv))
        + " now=" + to_string(atomic_int_load(atom)));
    var atom2 = atomic_int_new(10);
    println("fetch_sub_plain_prev="
        + to_string(atomic_int_fetch_sub(atom2, 3))
        + " now=" + to_string(atomic_int_load(atom2)));
    let token = cancel_token();
    let hi = gen_async_collect(gen_async_range(
        maxv - 1, maxv, 5, 0, 4, token));
    println("gen_hi_len=" + to_string(hi.len())
        + " v=" + to_string(hi[0]));
    let lo = gen_async_collect(gen_async_range(
        minv + 1, minv, 0 - 5, 0, 4, token));
    println("gen_lo_len=" + to_string(lo.len())
        + " v=" + to_string(lo[0]));
    let plain = gen_async_collect(gen_async_range(
        0, 10, 3, 0, 4, token));
    println("gen_plain_len=" + to_string(plain.len())
        + " last=" + to_string(plain[3]));
    println("hr_huge_checksum_ok=" + to_string(
        hr_snapshot_parse(
            &"HR1|1|2|body#99999999999999999999999").ok));
    let head = "HR1|99999999999999999999999|2|body";
    let forged = head + "#" + to_string(hr_checksum(&head));
    println("hr_huge_schema_ok="
        + to_string(hr_snapshot_parse(&forged).ok));
    let snap = hr_snapshot_make(1, 2, &"body#x");
    println("hr_roundtrip="
        + to_string(hr_snapshot_parse(&snap).ok)
        + "/" + hr_snapshot_parse(&snap).body);
    println("dbg_cond_min=" + to_string(dbg_condition_holds(
        &"==", &"-9223372036854775808",
        &"-9223372036854775808")));
    println("dbg_cond_huge=" + to_string(dbg_condition_holds(
        &">", &"99999999999999999999999", &"5")));
    println("dbg_cond_plain=" + to_string(dbg_condition_holds(
        &"<", &"3", &"5")));
    println("dbg_float_nan=" + dbg_format_float(0.0 / 0.0));
    println("dbg_float_inf=" + dbg_format_float(1.0 / 0.0));
    println("dbg_float_neg_inf="
        + dbg_format_float(0.0 - 1.0 / 0.0));
    println("dbg_float_1e18=" + dbg_format_float(1e18));
    println("dbg_float_plain=" + dbg_format_float(0.0 - 2.5));
    println("net_backoff_cap=" + to_string(
        net_backoff_ms(1, 4611686018427387904, maxv)));
    println("net_backoff_plain="
        + to_string(net_backoff_ms(3, 100, 5000)));
    println("mqtt5_backoff_cap=" + to_string(
        mqtt5_backoff_ms(4611686018427387904, maxv, 1)));
    println("mqtt5_backoff_zero="
        + to_string(mqtt5_backoff_ms(0, 5000, maxv)));
    println("mqtt5_backoff_plain="
        + to_string(mqtt5_backoff_ms(100, 5000, 3)));
    println("cloud_backoff_cap=" + to_string(
        cloud_backoff_ms(4611686018427387904, maxv, 1)));
    println("cloud_backoff_plain="
        + to_string(cloud_backoff_ms(100, 5000, 3)));
    println("dns_backoff_cap=" + to_string(dns_backoff_ms(
        1, 4611686018427387904, maxv, 0, 0)));
    println("dns_backoff_zero="
        + to_string(dns_backoff_ms(maxv, 0, 5000, 0, 0)));
    println("dns_backoff_jitter_max=" + to_string(
        dns_backoff_ms(0, 100, 5000, maxv, 0 - 5)));
    println("dns_backoff_plain="
        + to_string(dns_backoff_ms(3, 100, 5000, 0, 0)));
    println("mob_backoff_cap=" + to_string(
        mob_backoff_ms(1, 4611686018427387904, maxv, 42)));
    let mob_plain = mob_backoff_ms(3, 100, 5000, 42);
    println("mob_backoff_plain_in_range="
        + to_string(mob_plain >= 800 && mob_plain < 900));
    var heap = int_heap_new();
    int_heap_push(&mut heap, 5);
    int_heap_push(&mut heap, 1);
    int_heap_push(&mut heap, 4);
    int_heap_push(&mut heap, 1);
    var heap_out = "";
    var popping = true;
    while popping {{
        match int_heap_pop(&mut heap) {{
            Some(v) => {{ heap_out = heap_out + to_string(v); }},
            None => {{ popping = false; }},
        }};
    }}
    println("heap_pop=" + heap_out);
    var pq = str_pq_new();
    str_pq_push(&mut pq, 2, &"b");
    str_pq_push(&mut pq, 1, &"a");
    str_pq_push(&mut pq, 2, &"c");
    var pq_out = "";
    popping = true;
    while popping {{
        match str_pq_pop(&mut pq) {{
            Some(v) => {{ pq_out = pq_out + v; }},
            None => {{ popping = false; }},
        }};
    }}
    println("pq_pop=" + pq_out);
    var lru = str_lru_new(2);
    str_lru_put(&mut lru, &"a", &"1");
    str_lru_put(&mut lru, &"b", &"2");
    match str_lru_get(&mut lru, &"a") {{
        Some(v) => println("lru_get_a=" + v),
        None => println("lru_get_a=none"),
    }};
    match str_lru_put(&mut lru, &"c", &"3") {{
        Some(evicted) => println("lru_evicted=" + evicted),
        None => println("lru_evicted=none"),
    }};
    var deque = int_deque_new();
    int_deque_push_back(&mut deque, 2);
    int_deque_push_front(&mut deque, 1);
    int_deque_push_back(&mut deque, 3);
    match int_deque_pop_front(&mut deque) {{
        Some(v) => println("deque_front=" + to_string(v)),
        None => println("deque_front=none"),
    }};
    match int_deque_pop_back(&mut deque) {{
        Some(v) => println("deque_back=" + to_string(v)),
        None => println("deque_back=none"),
    }};
    let order = sort_argsort_ints_parallel_ex(
        &[3, 1, 3, 1], 4, 0);
    println("argsort=" + to_string(order[0]) + ","
        + to_string(order[1]) + "," + to_string(order[2])
        + "," + to_string(order[3]));
    var g = state_new();
    let count = state_signal(&mut g, 0);
    var hist = state_history_new(count, 10);
    state_history_set(&mut g, &mut hist, 5);
    state_history_set(&mut g, &mut hist, 9);
    match state_history_undo(&mut g, &mut hist) {{
        Some(v) => println("hist_undo=" + to_string(v)
            + " now=" + to_string(state_peek(&mut g, count))),
        None => println("hist_undo=none"),
    }};
    match state_history_redo(&mut g, &mut hist) {{
        Some(v) => println("hist_redo=" + to_string(v)
            + " now=" + to_string(state_peek(&mut g, count))),
        None => println("hist_redo=none"),
    }};
    var nav = nav_new();
    nav_add_route(&mut nav, &"/", &"home");
    nav_add_route(&mut nav, &"/users/:id", &"user");
    nav_push(&mut nav, &"/");
    nav_push(&mut nav, &"/users/42");
    let snapshot = nav_stack_snapshot(&nav);
    var nav2 = nav_new();
    println("nav_restore_no_routes="
        + to_string(nav_stack_restore(&mut nav2, &snapshot)));
    nav_add_route(&mut nav2, &"/", &"home");
    nav_add_route(&mut nav2, &"/users/:id", &"user");
    println("nav_restore="
        + to_string(nav_stack_restore(&mut nav2, &snapshot))
        + " depth=" + to_string(nav_depth(&nav2))
        + " current=" + nav_current_path(&nav2));
    return 0;
}}
"""

EXPECTED = [
    "scrub2_len=29 leak1=false leak2=false",
    "scrub20_len=259 leak19=false leak16=false",
    "scrub_bearer_len=26 leak=false",
    "scrub_basic_len=13 leak=false",
    "scrub_bearer_word_len=18",
    "mul_min_1=-9223372036854775808",
    "mul_1_min=-9223372036854775808",
    "mul_min_neg1=9223372036854775807",
    "product_min_1=-9223372036854775808",
    "product_plain=-24",
    "crt_changed=100 next=-1",
    "fetch_sub_min_prev=-1 now=9223372036854775807",
    "fetch_sub_plain_prev=10 now=7",
    "gen_hi_len=1 v=9223372036854775806",
    "gen_lo_len=1 v=-9223372036854775807",
    "gen_plain_len=4 last=9",
    "hr_huge_checksum_ok=false",
    "hr_huge_schema_ok=false",
    "hr_roundtrip=true/body#x",
    "dbg_cond_min=true",
    "dbg_cond_huge=false",
    "dbg_cond_plain=true",
    "dbg_float_nan=NaN",
    "dbg_float_inf=Infinity",
    "dbg_float_neg_inf=-Infinity",
    "dbg_float_1e18=1000000000000000000.000",
    "dbg_float_plain=-2.500",
    "net_backoff_cap=9223372036854775807",
    "net_backoff_plain=800",
    "mqtt5_backoff_cap=9223372036854775807",
    "mqtt5_backoff_zero=0",
    "mqtt5_backoff_plain=800",
    "cloud_backoff_cap=9223372036854775807",
    "cloud_backoff_plain=802",
    "dns_backoff_cap=9223372036854775807",
    "dns_backoff_zero=0",
    "dns_backoff_jitter_max=105",
    "dns_backoff_plain=800",
    "mob_backoff_cap=9223372036854775807",
    "mob_backoff_plain_in_range=true",
    "heap_pop=1145",
    "pq_pop=abc",
    "lru_get_a=1",
    "lru_evicted=b",
    "deque_front=1",
    "deque_back=3",
    "argsort=1,3,0,2",
    "hist_undo=5 now=5",
    "hist_redo=9 now=9",
    "nav_restore_no_routes=false",
    "nav_restore=true depth=2 current=/users/42",
]

yevc = None
for cand in (ROOT / "target/release/yevc",
             ROOT / "target/debug/yevc",
             ROOT.parent / "yev/target/release/yevc",
             ROOT.parent / "yev/target/debug/yevc"):
    if cand.exists() and os.access(cand, os.X_OK):
        yevc = str(cand)
        break
if yevc is None:
    yevc = shutil.which("yevc")

if yevc is None:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe55b.yev"
        probe.write_text(PROBE.format(root=ROOT))
        r = subprocess.run([yevc, "run", str(probe)],
                           capture_output=True, text=True,
                           timeout=300)
        got = r.stdout.rstrip("\n").splitlines()
        check("probe compiles and runs", r.returncode == 0)
        if got != EXPECTED:
            print("expected:", EXPECTED)
            print("got:     ", got)
            print("stderr:  ", r.stderr[:500])
        check("probe output exact (%d lines)" % len(EXPECTED),
              got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
