#!/usr/bin/env python3
"""Closure check: yev.collections (spec ch20.3) entirely.

Probes the generic catalog (map/filter/flatMap/reduce/fold/
first/last/any/all/groupBy/sorted/distinct/zip/chunked/
binarySearch), Ordering/Comparable/Hashable, generic Map,
SortedList/SearchResult and the lazy Seq layer (ch10.2)
against independent Python references: randomized lists over
Int/String/Float/Bool plus a user-defined Comparable+Hashable
struct, short-circuit and laziness call counters, panic
contracts, and an outside-developer trial program
(examples/collections_catalog.yev).
"""
import bisect
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF_COUNT = [0]
rng = random.Random(20261225)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def parse_refs(out):
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def yev_ints(xs):
    return "[" + ", ".join(str(x) for x in xs) + "]"


def yev_strs(xs):
    return "[" + ", ".join('"' + x + '"' for x in xs) + "]"


def enc_ints(xs):
    return ",".join(str(x) for x in xs)


def enc_strs(xs):
    return "|".join(xs)


# Randomized fixtures (Python reference inputs).
int_lists = [
    [], [7], [5, 3, 8, 3, 1], [0, -1, 1, -1, 0],
    [rng.randint(-50, 50) for _ in range(60)],
    [rng.randint(0, 5) for _ in range(80)],
    [rng.randint(-10**12, 10**12) for _ in range(40)],
]
word_pool = ["apple", "pear", "fig", "apple", "kiwi", "fig", "plum",
             "date", "pear", "fig"]
str_lists = [[], ["solo"], word_pool[:],
             [rng.choice(word_pool) for _ in range(50)]]
sorted_ints = sorted(rng.randint(0, 30) for _ in range(70))
search_targets = [-1, 0, 7, 15, 30, 31, sorted_ints[10],
                  sorted_ints[-1]]
big = [rng.randint(-1000, 1000) for _ in range(300)]
pairs = [(rng.randint(0, 9), i) for i in range(120)]  # stability

HEADER = f'''
import "{ROOT}/std/collections.yev";
fn ref(name: &String, value: &String) -> Unit {{
    println("REF " + name + "=" + value);
}}
fn enc_ints(xs: &List<Int>) -> String {{
    var out = "";
    var i = 0;
    while i < xs.len() {{
        if i > 0 {{ out = out + ","; }}
        out = out + f"{{xs[i]}}";
        i = i + 1;
    }}
    return out;
}}
fn enc_strs(xs: &List<String>) -> String {{
    var out = "";
    var i = 0;
    while i < xs.len() {{
        if i > 0 {{ out = out + "|"; }}
        out = out + xs[i];
        i = i + 1;
    }}
    return out;
}}
fn enc_bools(xs: &List<Bool>) -> String {{
    var out = "";
    var i = 0;
    while i < xs.len() {{
        if i > 0 {{ out = out + ","; }}
        if xs[i] {{ out = out + "1"; }} else {{ out = out + "0"; }}
        i = i + 1;
    }}
    return out;
}}
fn float_token(x: Float) -> String {{
    if x != x {{ return "nan"; }}
    if x > 1.0e308 {{ return "inf"; }}
    if x < 0.0 - 1.0e308 {{ return "-inf"; }}
    if x == 0.0 {{
        if 1.0 / x < 0.0 {{ return "-0"; }}
        return "0";
    }}
    return f"{{x}}";
}}
fn enc_floats(xs: &List<Float>) -> String {{
    var out = "";
    var i = 0;
    while i < xs.len() {{
        if i > 0 {{ out = out + ","; }}
        out = out + float_token(xs[i]);
        i = i + 1;
    }}
    return out;
}}
fn opt_int(x: Option<Int>) -> String {{
    match x {{
        Some(v) => {{ return f"{{v}}"; }},
        None => {{ return "none"; }}
    }};
}}
fn opt_list_int(x: Option<List<Int> >) -> List<Int> {{
    match x {{
        Some(v) => {{ return v; }},
        None => {{ return []; }}
    }};
}}
fn opt_sorted_list(x: Option<SortedList<Int> >) -> SortedList<Int> {{
    match x {{
        Some(v) => {{ return v; }},
        None => {{
            let empty: List<Int> = [];
            return SortedList {{ items: empty }};
        }}
    }};
}}
fn opt_str(x: Option<String>) -> String {{
    match x {{
        Some(v) => {{ return v; }},
        None => {{ return "none"; }}
    }};
}}
struct Counter {{
    n: Int
}}
struct Point {{
    x: Int,
    y: Int
}}
impl Comparable for Point {{
    fn compare(self: &Self, other: &Self) -> Ordering {{
        if self.x != other.x {{
            return ordering_from_int(self.x - other.x);
        }}
        return ordering_from_int(self.y - other.y);
    }}
}}
impl Hashable for Point {{
    fn hash_value(self: &Self) -> Int {{
        return collections_hash_mix(
            collections_hash_mix(7, self.x), self.y);
    }}
}}
'''


def build_program():
    lines = [HEADER, "fn main() -> Int {"]
    for idx, xs in enumerate(int_lists):
        lines.append(f"    let xs{idx}: List<Int> = {yev_ints(xs)};")
        lines.append(
            f'    ref(&"map{idx}", &enc_ints(&map(&xs{idx}, '
            f'|v: &Int| -> Int {{ return v * 3 - 1; }})));')
        lines.append(
            f'    ref(&"filter{idx}", &enc_ints(&filter(&xs{idx}, '
            f'|v: &Int| -> Bool {{ return v % 2 == 0; }})));')
        lines.append(
            f'    ref(&"flat{idx}", &enc_ints(&flatMap(&xs{idx}, '
            f'|v: &Int| -> List<Int> {{ let x = v + 0; '
            f'if x % 2 == 0 {{ return [x, x]; }} return []; }})));')
        lines.append(
            f'    ref(&"reduce{idx}", &opt_int(reduce(&xs{idx}, '
            f'|a: Int, v: &Int| -> Int {{ return a + v; }})));')
        lines.append(
            f'    ref(&"fold{idx}", &f"{{fold(&xs{idx}, 100, '
            f'|a: Int, v: &Int| -> Int {{ return a - v; }})}}");')
        lines.append(
            f'    ref(&"first{idx}", &opt_int(first(&xs{idx})));')
        lines.append(
            f'    ref(&"last{idx}", &opt_int(last(&xs{idx})));')
        lines.append(
            f'    ref(&"any{idx}", &f"{{any(&xs{idx}, '
            f'|v: &Int| -> Bool {{ return v > 40; }})}}");')
        lines.append(
            f'    ref(&"all{idx}", &f"{{all(&xs{idx}, '
            f'|v: &Int| -> Bool {{ return v > 0 - 60; }})}}");')
        lines.append(
            f'    ref(&"distinct{idx}", &enc_ints(&distinct(&xs{idx})));')
        lines.append(
            f'    ref(&"distinct_h{idx}", '
            f'&enc_ints(&distinct_hashed(&xs{idx})));')
        lines.append(
            f'    ref(&"sorted{idx}", '
            f'&enc_ints(&sorted_natural(&xs{idx})));')
        lines.append(
            f'    ref(&"sorted_desc{idx}", &enc_ints(&sorted(&xs{idx}, '
            f'|a: &Int, b: &Int| -> Ordering '
            f'{{ return ordering_from_int(b - a); }})));')
        lines.append(
            f'    ref(&"chunk{idx}", &f"{{chunked(&xs{idx}, 3).len()}}");')
        lines.append(
            f'    let g{idx} = groupBy(&xs{idx}, '
            f'|v: &Int| -> Int {{ return ((v % 3) + 3) % 3; }});')
        lines.append(
            f'    ref(&"group_keys{idx}", &enc_ints(&g{idx}.keys));')
        for k in range(3):
            lines.append(
                f'    ref(&"group{idx}_{k}", &enc_ints('
                f'&opt_list_int(gmap_get(&g{idx}, &{k}))));')
        lines.append(
            f'    ref(&"find{idx}", &opt_int(find(&xs{idx}, '
            f'|v: &Int| -> Bool {{ return v % 7 == 0; }})));')
        lines.append(
            f'    ref(&"count{idx}", &f"{{count_where(&xs{idx}, '
            f'|v: &Int| -> Bool {{ return v < 0; }})}}");')
        lines.append(
            f'    let en{idx} = enumerate(&xs{idx});')
        lines.append(
            f'    ref(&"enum_len{idx}", &f"{{en{idx}.len()}}");')
        if xs:
            lines.append(
                f'    ref(&"enum_last{idx}", '
                f'&f"{{en{idx}[en{idx}.len() - 1].0}}'
                f':{{en{idx}[en{idx}.len() - 1].1}}");')
    for idx, ws in enumerate(str_lists):
        lines.append(f"    let ws{idx}: List<String> = {yev_strs(ws)};")
        lines.append(
            f'    ref(&"smap{idx}", &enc_ints(&map(&ws{idx}, '
            f'|w: &String| -> Int {{ return w.len(); }})));')
        lines.append(
            f'    ref(&"sfilter{idx}", &enc_strs(&filter(&ws{idx}, '
            f'|w: &String| -> Bool {{ return w.len() > 3; }})));')
        lines.append(
            f'    ref(&"ssorted{idx}", '
            f'&enc_strs(&sorted_natural(&ws{idx})));')
        lines.append(
            f'    ref(&"sdistinct{idx}", '
            f'&enc_strs(&distinct_hashed(&ws{idx})));')
        lines.append(
            f'    ref(&"sfold{idx}", &fold(&ws{idx}, "", '
            f'|a: String, w: &String| -> String '
            f'{{ return a + w + ";"; }}));')
        lines.append(
            f'    ref(&"sfirst{idx}", &opt_str(first(&ws{idx})));')
        lines.append(
            f'    let sg{idx} = group_by(&ws{idx}, '
            f'|w: &String| -> Int {{ return w.len(); }});')
        lines.append(
            f'    ref(&"sgroup_keys{idx}", &enc_ints(&sg{idx}.keys));')
        lines.append(
            f'    let sz{idx} = zip(&ws{idx}, &ws{idx});')
        lines.append(
            f'    ref(&"szip_len{idx}", &f"{{sz{idx}.len()}}");')
    # zip truncation both directions
    lines.append('    let za: List<Int> = [1, 2, 3, 4];')
    lines.append('    let zb: List<String> = ["a", "b"];')
    lines.append('    let zp = zip(&za, &zb);')
    lines.append('    ref(&"zip_len", &f"{zp.len()}");')
    lines.append('    ref(&"zip_1", &f"{zp[1].0}:{zp[1].1}");')
    lines.append('    let zp2 = zip(&zb, &za);')
    lines.append('    ref(&"zip2_len", &f"{zp2.len()}");')
    # binary search: duplicates, insertion points, strings
    lines.append(
        f"    let sorted_xs: List<Int> = {yev_ints(sorted_ints)};")
    lines.append(
        "    let sl = sorted_list_from_sorted_by(&sorted_xs, "
        "|a: &Int, b: &Int| -> Ordering "
        "{ return ordering_from_int(a - b); });")
    lines.append(
        '    match sl { Some(_) => { ref(&"sl_ok", &"true"); }, '
        'None => { ref(&"sl_ok", &"false"); } };')
    lines.append(
        "    let sl_list = opt_sorted_list("
        "sorted_list_from_sorted_by(&sorted_xs, "
        "|a: &Int, b: &Int| -> Ordering "
        "{ return ordering_from_int(a - b); }));")
    for ti, t in enumerate(search_targets):
        lines.append(f"    let target_{ti} = {t};")
        name = f"bs_{t}"
        lines.append(
            f'    let r_{ti} = binarySearch(&sl_list, '
            f'&target_{ti});')
        lines.append(
            f'    ref(&"{name}", '
            f'&f"{{r_{ti}.found}}:{{r_{ti}.index}}");')
    lines.append(
        '    let unsorted: List<Int> = [3, 1, 2];')
    lines.append(
        "    let bad = sorted_list_from_sorted_by(&unsorted, "
        "|a: &Int, b: &Int| -> Ordering "
        "{ return ordering_from_int(a - b); });")
    lines.append(
        '    match bad { Some(_) => { ref(&"sl_bad", &"true"); }, '
        'None => { ref(&"sl_bad", &"false"); } };')
    lines.append(
        '    let words_sorted = sorted_list_new(&ws2);')
    lines.append('    let fig = "fig";')
    lines.append(
        '    let wr = binary_search(&words_sorted, &fig);')
    lines.append(
        '    ref(&"bs_word", &f"{wr.found}:{wr.index}");')
    lines.append('    let absent = "zebra";')
    lines.append(
        '    let wr2 = binary_search(&words_sorted, &absent);')
    lines.append(
        '    ref(&"bs_word_absent", &f"{wr2.found}:{wr2.index}");')
    # stability: sort (key, original_index) by key only
    pair_lit = "[" + ", ".join(f"({k}, {i})" for k, i in pairs) + "]"
    lines.append(f"    let prs: List<(Int, Int)> = {pair_lit};")
    lines.append(
        "    let prs_sorted = sorted(&prs, "
        "|a: &(Int, Int), b: &(Int, Int)| -> Ordering "
        "{ return ordering_from_int(a.0 - b.0); });")
    lines.append(
        '    var prs_enc = "";')
    lines.append(
        "    var pi = 0; while pi < prs_sorted.len() { "
        'if pi > 0 { prs_enc = prs_enc + ","; } '
        'prs_enc = prs_enc + f"{prs_sorted[pi].0}:{prs_sorted[pi].1}"; '
        "pi = pi + 1; }")
    lines.append('    ref(&"stable", &prs_enc);')
    lines.append(f"    let big: List<Int> = {yev_ints(big)};")
    lines.append(
        '    ref(&"big_sorted", &enc_ints(&sorted_natural(&big)));')
    lines.append(
        '    ref(&"big_input_kept", &f"{big[0]}:{big[1]}");')
    # Float semantics
    lines.append(
        "    let floats: List<Float> = [2.5, 0.0 / 0.0, "
        "0.0 * (0.0 - 1.0), 0.0, 1.0 / 0.0, 0.0 - 1.0 / 0.0, -1.5, "
        "0.0 / 0.0, 2.5];")
    lines.append(
        '    ref(&"float_sorted", '
        '&enc_floats(&sorted_natural(&floats)));')
    lines.append(
        '    ref(&"float_distinct", '
        '&enc_floats(&distinct(&floats)));')
    lines.append(
        '    ref(&"float_distinct_total", '
        '&enc_floats(&distinct_floats_total(&floats)));')
    lines.append(
        "    let nan = 0.0 / 0.0; let pz = 0.0; "
        "let nz = 0.0 * (0.0 - 1.0); let inf = 1.0 / 0.0;")
    for name, a, b in [("cmp_nan_inf", "nan", "inf"),
                       ("cmp_nz_pz", "nz", "pz"),
                       ("cmp_pz_nz", "pz", "nz")]:
        lines.append(
            f'    ref(&"{name}", &f"{{ordering_to_int('
            f'compare_floats(&{a}, &{b}))}}");')
        lines.append(
            f'    ref(&"{name}_total", &f"{{ordering_to_int('
            f'compare_floats_total(&{a}, &{b}))}}");')
    # Bool
    lines.append(
        "    let bools: List<Bool> = [true, false, true, false];")
    lines.append(
        '    ref(&"bool_sorted", '
        '&enc_bools(&sorted_natural(&bools)));')
    lines.append(
        '    ref(&"bool_distinct", '
        '&enc_bools(&distinct_hashed(&bools)));')
    # hash contract: equal values hash equal
    lines.append(
        '    let h1 = "collections"; let h2 = "collections";')
    lines.append(
        '    ref(&"hash_str_eq", '
        '&f"{h1.hash_value() == h2.hash_value()}");')
    lines.append(
        '    let hi1 = 0 - 12345; let hi2 = 0 - 12345;')
    lines.append(
        '    ref(&"hash_int_eq", '
        '&f"{hi1.hash_value() == hi2.hash_value()}");')
    # user struct with Comparable + Hashable
    lines.append(
        "    let points: List<Point> = [Point { x: 2, y: 1 }, "
        "Point { x: 1, y: 9 }, Point { x: 2, y: 1 }, "
        "Point { x: 1, y: 2 }];")
    lines.append(
        "    let points_sorted = sorted_natural(&points);")
    lines.append(
        '    ref(&"points_sorted", &f"{points_sorted[0].x},'
        '{points_sorted[0].y};{points_sorted[3].x},'
        '{points_sorted[3].y}");')
    lines.append(
        "    let points_distinct = distinct_by(&points, "
        "|a: &Point, b: &Point| -> Bool "
        "{ return a.x == b.x && a.y == b.y; });")
    lines.append(
        '    ref(&"points_distinct", &f"{points_distinct.len()}");')
    lines.append(
        "    let psl = sorted_list_new(&points);")
    lines.append("    let needle = Point { x: 2, y: 1 };")
    lines.append(
        "    let pr = binary_search(&psl, &needle);")
    lines.append(
        '    ref(&"points_bs", &f"{pr.found}:{pr.index}");')
    # generic Map operations
    lines.append(
        "    var gm: Map<String, Int> = gmap_new();")
    lines.append('    let k_a = "a"; let k_b = "b";')
    lines.append(
        '    ref(&"gm_put1", &f"{gmap_put(&mut gm, "a", 1)}");')
    lines.append(
        '    ref(&"gm_put2", &f"{gmap_put(&mut gm, "b", 2)}");')
    lines.append(
        '    ref(&"gm_put3", &f"{gmap_put(&mut gm, "a", 10)}");')
    lines.append(
        '    ref(&"gm_get", &opt_int(gmap_get(&gm, &k_a)));')
    lines.append(
        '    ref(&"gm_keys", &enc_strs(&gmap_keys(&gm)));')
    lines.append(
        '    ref(&"gm_remove", &f"{gmap_remove(&mut gm, &k_a)}");')
    lines.append(
        '    ref(&"gm_size", &f"{gmap_size(&gm)}");')
    lines.append(
        '    ref(&"gm_missing", &opt_int(gmap_get(&gm, &k_a)));')
    # eager short-circuit counters
    lines.append("    var calls = Counter { n: 0 };")
    lines.append(
        "    let sc: List<Int> = [1, 2, 3, 4, 5];")
    lines.append(
        "    let any_r = any(&sc, |v: &Int| -> Bool "
        "{ calls.n = calls.n + 1; return v == 2; });")
    lines.append('    ref(&"sc_any", &f"{any_r}:{calls.n}");')
    lines.append("    calls.n = 0;")
    lines.append(
        "    let all_r = all(&sc, |v: &Int| -> Bool "
        "{ calls.n = calls.n + 1; return v < 3; });")
    lines.append('    ref(&"sc_all", &f"{all_r}:{calls.n}");')
    lines.append("    calls.n = 0;")
    lines.append(
        "    let find_r = find(&sc, |v: &Int| -> Bool "
        "{ calls.n = calls.n + 1; return v == 4; });")
    lines.append(
        '    ref(&"sc_find", &f"{opt_int(find_r)}:{calls.n}");')
    # lazy layer: values + laziness counters
    lines.append("    var lazy_calls = Counter { n: 0 };")
    lines.append(
        "    let lazy_chain = seq_take(seq_filter(seq_map("
        "seq_iterate(1, |v: &Int| -> Int { return v + 1; }), "
        "|v: &Int| -> Int { lazy_calls.n = lazy_calls.n + 1; "
        "return v * 10; }), "
        "|v: &Int| -> Bool { return v % 30 == 0; }), 3);")
    lines.append(
        '    ref(&"lazy_before_pull", &f"{lazy_calls.n}");')
    lines.append(
        "    let lazy_out = seq_collect(lazy_chain);")
    lines.append(
        '    ref(&"lazy_out", &enc_ints(&lazy_out));')
    lines.append(
        '    ref(&"lazy_calls", &f"{lazy_calls.n}");')
    lines.append(
        "    let range_out = seq_collect(seq_range(0 - 2, 4));")
    lines.append(
        '    ref(&"seq_range", &enc_ints(&range_out));')
    lines.append(
        "    let range_empty = seq_collect(seq_range(5, 5));")
    lines.append(
        '    ref(&"seq_range_empty", &f"{range_empty.len()}");')
    lines.append(
        "    let repeat_out = seq_collect(seq_take("
        'seq_repeat("x"), 3));')
    lines.append(
        '    ref(&"seq_repeat", &enc_strs(&repeat_out));')
    lines.append(
        "    let once_out = seq_collect(seq_once(42));")
    lines.append(
        '    ref(&"seq_once", &enc_ints(&once_out));')
    lines.append(
        "    let empty_seq: Seq<Int> = seq_empty();")
    lines.append(
        "    let empty_out = seq_collect(empty_seq);")
    lines.append(
        '    ref(&"seq_empty", &f"{empty_out.len()}");')
    lines.append(
        "    let skip_out = seq_collect(seq_skip("
        "seq_range(0, 10), 7));")
    lines.append(
        '    ref(&"seq_skip", &enc_ints(&skip_out));')
    lines.append(
        "    let scan_out = seq_collect(seq_scan(seq_range(1, 5), "
        "0, |a: Int, v: &Int| -> Int { return a + v; }));")
    lines.append(
        '    ref(&"seq_scan", &enc_ints(&scan_out));')
    lines.append(
        "    let sflat = seq_collect(seq_flat_map(seq_range(1, 4), "
        "|v: &Int| -> List<Int> { let x = v + 0; "
        "return [x, x * 100]; }));")
    lines.append(
        '    ref(&"seq_flat", &enc_ints(&sflat));')
    lines.append(
        "    let schunk = seq_collect(seq_chunked("
        "seq_range(0, 7), 3));")
    lines.append(
        '    ref(&"seq_chunk_lens", &f"{schunk.len()}'
        ':{schunk[2].len()}:{schunk[2][0]}");')
    lines.append(
        "    let sdist = seq_collect(seq_distinct("
        "seq_from_list([3, 1, 3, 2, 1, 3])));")
    lines.append(
        '    ref(&"seq_distinct", &enc_ints(&sdist));')
    lines.append(
        "    let senum = seq_collect(seq_enumerate("
        'seq_from_list(["a", "b"])));')
    lines.append(
        '    ref(&"seq_enum", &f"{senum[1].0}:{senum[1].1}");')
    lines.append(
        "    let szip = seq_collect(seq_zip(seq_range(0, 5), "
        'seq_from_list(["a", "b"])));')
    lines.append(
        '    ref(&"seq_zip", &f"{szip.len()}:{szip[1].0}'
        ':{szip[1].1}");')
    lines.append("    var term_calls = Counter { n: 0 };")
    lines.append(
        "    let seq_any_r = seq_any(seq_range(0, 100), "
        "|v: &Int| -> Bool { term_calls.n = term_calls.n + 1; "
        "return v == 3; });")
    lines.append(
        '    ref(&"seq_any_sc", &f"{seq_any_r}:{term_calls.n}");')
    lines.append(
        "    let seq_fold_r = seq_fold(seq_range(1, 101), 0, "
        "|a: Int, v: &Int| -> Int { return a + v; });")
    lines.append(
        '    ref(&"seq_fold", &f"{seq_fold_r}");')
    lines.append(
        "    let seq_first_r = seq_first(seq_iterate(9, "
        "|v: &Int| -> Int { return v + 1; }));")
    lines.append(
        '    ref(&"seq_first", &opt_int(seq_first_r));')
    lines.append(
        "    let seq_count_r = seq_count(seq_filter("
        "seq_range(0, 20), |v: &Int| -> Bool "
        "{ return v % 3 == 0; }));")
    lines.append(
        '    ref(&"seq_count", &f"{seq_count_r}");')
    # existing typed API regression spot-checks (additions only)
    lines.append(
        "    let legacy: List<Int> = [4, 1, 4, 2];")
    lines.append(
        '    ref(&"legacy_map", &enc_ints(&list_map_ints(&legacy, '
        '|v: Int| -> Int { return v + 1; })));')
    lines.append(
        '    ref(&"legacy_chunk0", '
        '&f"{list_chunk_ints(&legacy, 0).len()}");')
    lines.append(
        '    ref(&"legacy_unique", '
        '&enc_ints(&list_unique_ints(&legacy)));')
    lines.append(
        '    ref(&"legacy_bs", '
        '&f"{list_binary_search_ints(&sorted_xs, 7)}");')
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines)


def expected():
    exp = {}
    for idx, xs in enumerate(int_lists):
        exp[f"map{idx}"] = enc_ints([x * 3 - 1 for x in xs])
        exp[f"filter{idx}"] = enc_ints([x for x in xs if x % 2 == 0])
        exp[f"flat{idx}"] = enc_ints(
            [y for x in xs if x % 2 == 0 for y in (x, x)])
        exp[f"reduce{idx}"] = str(sum(xs)) if xs else "none"
        acc = 100
        for x in xs:
            acc -= x
        exp[f"fold{idx}"] = str(acc)
        exp[f"first{idx}"] = str(xs[0]) if xs else "none"
        exp[f"last{idx}"] = str(xs[-1]) if xs else "none"
        exp[f"any{idx}"] = str(any(x > 40 for x in xs)).lower()
        exp[f"all{idx}"] = str(all(x > -60 for x in xs)).lower()
        exp[f"distinct{idx}"] = enc_ints(list(dict.fromkeys(xs)))
        exp[f"distinct_h{idx}"] = exp[f"distinct{idx}"]
        exp[f"sorted{idx}"] = enc_ints(sorted(xs))
        exp[f"sorted_desc{idx}"] = enc_ints(sorted(xs, reverse=True))
        exp[f"chunk{idx}"] = str((len(xs) + 2) // 3 if xs else 0)
        groups = {}
        for x in xs:
            groups.setdefault(x % 3, []).append(x)
        exp[f"group_keys{idx}"] = enc_ints(list(groups.keys()))
        for k in range(3):
            exp[f"group{idx}_{k}"] = enc_ints(groups.get(k, []))
        found = [x for x in xs if x % 7 == 0]
        exp[f"find{idx}"] = str(found[0]) if found else "none"
        exp[f"count{idx}"] = str(sum(1 for x in xs if x < 0))
        exp[f"enum_len{idx}"] = str(len(xs))
        if xs:
            exp[f"enum_last{idx}"] = f"{len(xs) - 1}:{xs[-1]}"
    for idx, ws in enumerate(str_lists):
        exp[f"smap{idx}"] = enc_ints([len(w) for w in ws])
        exp[f"sfilter{idx}"] = enc_strs([w for w in ws if len(w) > 3])
        exp[f"ssorted{idx}"] = enc_strs(sorted(ws))
        exp[f"sdistinct{idx}"] = enc_strs(list(dict.fromkeys(ws)))
        exp[f"sfold{idx}"] = "".join(w + ";" for w in ws)
        exp[f"sfirst{idx}"] = ws[0] if ws else "none"
        keys = {}
        for w in ws:
            keys.setdefault(len(w), []).append(w)
        exp[f"sgroup_keys{idx}"] = enc_ints(list(keys.keys()))
        exp[f"szip_len{idx}"] = str(len(ws))
    exp["zip_len"] = "2"
    exp["zip_1"] = "2:b"
    exp["zip2_len"] = "2"
    exp["sl_ok"] = "true"
    for t in search_targets:
        at = bisect.bisect_left(sorted_ints, t)
        found = at < len(sorted_ints) and sorted_ints[at] == t
        exp[f"bs_{t}"] = f"{str(found).lower()}:{at}"
    exp["sl_bad"] = "false"
    ws_sorted = sorted(str_lists[2])
    at = bisect.bisect_left(ws_sorted, "fig")
    exp["bs_word"] = f"true:{at}"
    at = bisect.bisect_left(ws_sorted, "zebra")
    exp["bs_word_absent"] = f"false:{at}"
    exp["stable"] = ",".join(
        f"{k}:{i}" for k, i in sorted(pairs, key=lambda p: p[0]))
    exp["big_sorted"] = enc_ints(sorted(big))
    exp["big_input_kept"] = f"{big[0]}:{big[1]}"
    exp["float_sorted"] = "-inf,-1.5,-0,0,2.5,2.5,inf,nan,nan"
    exp["float_distinct"] = "2.5,nan,-0,inf,-inf,-1.5,nan"
    exp["float_distinct_total"] = "2.5,nan,-0,0,inf,-inf,-1.5"
    exp["cmp_nan_inf"] = "1"
    # Closure15: 0.0/0.0 is a negative NaN on x86 (indefinite
    # QNaN), and totalOrder now sees its sign via float_bits,
    # so it sorts below -inf, not above +inf.
    exp["cmp_nan_inf_total"] = "-1"
    exp["cmp_nz_pz"] = "0"
    exp["cmp_nz_pz_total"] = "-1"
    exp["cmp_pz_nz"] = "0"
    exp["cmp_pz_nz_total"] = "1"
    exp["bool_sorted"] = "0,0,1,1"
    exp["bool_distinct"] = "1,0"
    exp["hash_str_eq"] = "true"
    exp["hash_int_eq"] = "true"
    exp["points_sorted"] = "1,2;2,1"
    exp["points_distinct"] = "3"
    exp["points_bs"] = "true:2"
    exp["gm_put1"] = "true"
    exp["gm_put2"] = "true"
    exp["gm_put3"] = "false"
    exp["gm_get"] = "10"
    exp["gm_keys"] = "a|b"
    exp["gm_remove"] = "true"
    exp["gm_size"] = "1"
    exp["gm_missing"] = "none"
    exp["sc_any"] = "true:2"
    exp["sc_all"] = "false:3"
    exp["sc_find"] = "4:4"
    exp["lazy_before_pull"] = "0"
    exp["lazy_out"] = "30,60,90"
    # map runs for source 1..9 to reach 30/60/90 after filter
    exp["lazy_calls"] = "9"
    exp["seq_range"] = "-2,-1,0,1,2,3"
    exp["seq_range_empty"] = "0"
    exp["seq_repeat"] = "x|x|x"
    exp["seq_once"] = "42"
    exp["seq_empty"] = "0"
    exp["seq_skip"] = "7,8,9"
    exp["seq_scan"] = "1,3,6,10"
    exp["seq_flat"] = "1,100,2,200,3,300"
    exp["seq_chunk_lens"] = "3:1:6"
    exp["seq_distinct"] = "3,1,2"
    exp["seq_enum"] = "1:b"
    exp["seq_zip"] = "2:1:b"
    exp["seq_any_sc"] = "true:4"
    exp["seq_fold"] = "5050"
    exp["seq_first"] = "9"
    exp["seq_count"] = "7"
    exp["legacy_map"] = "5,2,5,3"
    exp["legacy_chunk0"] = "0"
    exp["legacy_unique"] = "4,1,2"
    at = bisect.bisect_left(sorted_ints, 7)
    if at < len(sorted_ints) and sorted_ints[at] == 7:
        # legacy binary search: some matching index
        exp["legacy_bs"] = None  # checked as range below
    else:
        exp["legacy_bs"] = str(-at - 1)
    return exp


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        src = td / "closure_collections.yev"
        src.write_text(build_program())
        exe = td / "closure_collections"
        run([str(YEVC), "build", str(src), "-o", str(exe)])
        refs = parse_refs(run([str(exe)]))
        exp = expected()
        for name, want in exp.items():
            if want is None:
                got = int(refs[name])
                REF_COUNT[0] += 1
                if sorted_ints[got] != 7:
                    print(f"REF MISMATCH {name}: index {got} "
                          f"does not hold 7")
                    sys.exit(1)
            else:
                exact(name, refs.get(name), want)
        # panic contracts: chunked / seq_chunked with size <= 0
        for name, body in [
            ("chunked_zero",
             "let xs: List<Int> = [1, 2];\n"
             "    let c = chunked(&xs, 0);\n"
             "    println(c.len());"),
            ("chunked_negative",
             "let xs: List<Int> = [1, 2];\n"
             "    let c = chunked(&xs, 0 - 3);\n"
             "    println(c.len());"),
            ("seq_chunked_zero",
             "let c = seq_chunked(seq_range(0, 5), 0);\n"
             "    println(seq_count(c));"),
        ]:
            psrc = td / f"{name}.yev"
            psrc.write_text(
                f'import "{ROOT}/std/collections.yev";\n'
                f"fn main() -> Int {{\n    {body}\n"
                "    return 0;\n}\n")
            pexe = td / name
            run([str(YEVC), "build", str(psrc), "-o", str(pexe)])
            r = subprocess.run([str(pexe)], capture_output=True,
                               text=True)
            REF_COUNT[0] += 1
            if r.returncode == 0 or "size must be positive" \
                    not in (r.stdout + r.stderr):
                print(f"PANIC CONTRACT FAILED {name}: "
                      f"exit={r.returncode} out={r.stdout!r} "
                      f"err={r.stderr!r}")
                sys.exit(1)
        # outside-developer trial: the shipped example
        trial = ROOT / "examples" / "collections_catalog.yev"
        texe = td / "collections_catalog"
        run([str(YEVC), "build", str(trial), "-o", str(texe)])
        out = run([str(texe)])
        for needle in [
            "orders by city: Cairo=3 Giza=2",
            "top order total: 950",
            "search 950: found=true index=5",
            "lazy first 3 doubled evens: 4,8,12",
            "distinct cities: Cairo,Giza,Alex",
        ]:
            REF_COUNT[0] += 1
            if needle not in out:
                print(f"OUTSIDE TRIAL MISSING {needle!r}\n{out}")
                sys.exit(1)
    print(f"check_closure_collections: PASS "
          f"({REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
