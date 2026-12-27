#!/usr/bin/env python3
"""Closure batch 19 track A (stages 1-3 remainders).

Markdown: Unicode flanking classification (CommonMark
whitespace = Zs + tab/LF/FF/CR, punctuation = general
categories P/S) against commonmark.py on cases with
Unicode punctuation/whitespace adjacent to delimiters.
ML: ONNX control-flow subgraphs (If, Loop incl. scan
outputs and string loop-carried state, Scan with axes/
directions, nested If-in-Loop), string tensors
(initializers, Constant, Gather/Concat/Reshape/
Transpose/Squeeze/Unsqueeze/Flatten/Size/Shape/Equal/
Cast), and numeric comparison/logical/Where ops, from
hand-encoded protobuf against Python/NumPy references.
Blocked tracks untouched: yev.net runtime UTS #46/DNSSEC,
yev.device/media. No new std units.
"""
import os
import site
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

_user_site = site.getusersitepackages()
if _user_site and _user_site not in sys.path:
    sys.path.append(_user_site)

import commonmark
import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def find_yevc():
    env = os.environ.get("YEVC")
    if env:
        return Path(env)
    for cand in (ROOT / "target" / "release" / "yevc",
                 ROOT.parent / "yev" / "target" / "release"
                 / "yevc"):
        if cand.exists():
            return cand
    return ROOT / "target" / "release" / "yevc"


YEVC = find_yevc()
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def run(exe, *args):
    result = subprocess.run(
        [str(exe), *args], capture_output=True, text=True,
        timeout=600)
    if result.returncode != 0:
        raise RuntimeError(
            f"run {exe} {args} failed:\n"
            f"{result.stdout}{result.stderr}")
    return result.stdout


def yev_str(s):
    return '"' + s.replace("\\", "\\\\").replace(
        '"', '\\"').replace("\n", "\\n") + '"'


# ---------- Markdown ----------
MD_CASES = [
    "«*a*»", "a\u00a0*b*", "_a_\u060cb", "x\u2014*a*\u2014y",
    "«_a_»", "a\u3000*b* c", "*a*\u061f", "foo\u00a0_bar_ baz",
    "\u20ac*a*\u20ac", "«**a**»", "a\u00a0_b_ c", "_a_\u00a0b",
    "x\u2026*y* z", "*a*\u2026b", "a\u2003*b*", "\u00a1*a*!",
    "«*a* b»", "_a_\u2014b", "a\u2014_b_\u2014c",
    "*a* \u00a0*b*", "foo\u2009*bar*", "\u201c*a*\u201d",
    "\u2018_a_\u2019", "a*b*\u060c c", "*\u00a0a*",
    "a \u00a0 *b* c", "**a**\u060cb", "_a__b_",
    "x\u00b7*y*\u00b7z", "\u3001*a*\u3002",
]

PROBE_MD = r'''
fn md_mode() -> Int {
    let cases: List<String> = [__CASES__];
    var i = 0;
    while i < cases.len() {
        print("md");
        print(i);
        print("=");
        print(md_to_html(&cases[i]));
        i = i + 1;
    }
    return 0;
}
'''

# ---------- ONNX protobuf encoding ----------
def varint(n):
    n &= (1 << 64) - 1
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            out += bytes([b])
            return out


def tag(field, wire):
    return varint((field << 3) | wire)


def ld(field, payload):
    if isinstance(payload, str):
        payload = payload.encode()
    return tag(field, 2) + varint(len(payload)) + payload


def vi(field, value):
    return tag(field, 0) + varint(value)


def tensor(name, dims, dtype, floats=None, ints=None,
           strings=None):
    out = b""
    for d in dims:
        out += vi(1, d)
    out += vi(2, dtype)
    if floats is not None:
        out += ld(4, b"".join(struct.pack("<f", v)
                              for v in floats))
    if ints is not None:
        out += ld(7, b"".join(varint(v) for v in ints))
    if strings is not None:
        for s in strings:
            out += ld(6, s)
    out += ld(8, name)
    return out


def ftensor(name, dims, values):
    return tensor(name, dims, 1, floats=values)


def itensor(name, dims, values):
    return tensor(name, dims, 7, ints=values)


def btensor(name, dims, values):
    return tensor(name, dims, 9, ints=values)


def stensor(name, dims, values):
    return tensor(name, dims, 8, strings=values)


def attr_int(name, value):
    return ld(1, name) + vi(3, value)


def attr_ints(name, values):
    return ld(1, name) + ld(8, b"".join(varint(v)
                                         for v in values))


def attr_graph(name, graph_bytes):
    return ld(1, name) + ld(6, graph_bytes)


def attr_tensor(name, tensor_bytes):
    return ld(1, name) + ld(5, tensor_bytes)


def node(op, inputs, outputs, attrs=()):
    out = b""
    for i in inputs:
        out += ld(1, i)
    for o in outputs:
        out += ld(2, o)
    out += ld(4, op)
    for a in attrs:
        out += ld(5, a)
    return out


def const_node(out_name, tensor_bytes):
    return node("Constant", [], [out_name],
                [attr_tensor("value", tensor_bytes)])


def graph(nodes, inits, inputs, outputs, name="g"):
    out = b""
    for n in nodes:
        out += ld(1, n)
    out += ld(2, name)
    for t in inits:
        out += ld(5, t)
    for i in inputs:
        out += ld(11, ld(1, i))
    for o in outputs:
        out += ld(12, ld(1, o))
    return out


def model(graph_bytes):
    return (vi(1, 8) + ld(7, graph_bytes)
            + ld(8, vi(2, 18)))


PROBE_ONNX = r'''
fn micro(v: Float) -> Int {
    if v >= 0.0 {
        return toInt(v * 1000000.0 + 0.5);
    }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}

fn read_all(path: String) -> String {
    match read_file(&path) {
        Ok(v) => { return v; },
        Err(e) => { return ""; }
    };
}

// Spec tokens, whitespace separated:
//   N name rank dims... micro-values...
//   S name rank dims... count len:bytes...
fn onnx_mode() -> Int {
    let bytes = read_all(arg(1));
    let wanted = arg(2);
    let spec = read_all(arg(3));
    var pos: List<Int> = [0];
    var names: List<String> = [];
    var shapes: List<List<Int>> = [];
    var datas: List<List<Float>> = [];
    var str_names: List<String> = [];
    var str_shapes: List<List<Int>> = [];
    var str_datas: List<List<String>> = [];
    while true {
        let kind = next_word(&spec, &mut pos);
        if kind.len() == 0 {
            break;
        }
        let name = next_word(&spec, &mut pos);
        let rank = parse_int(&next_word(&spec, &mut pos));
        var shape: List<Int> = [];
        var numel = 1;
        var d = 0;
        while d < rank {
            let dim = parse_int(
                &next_word(&spec, &mut pos));
            shape.push(dim);
            numel = numel * dim;
            d = d + 1;
        }
        if kind == "N" {
            var data: List<Float> = [];
            var i = 0;
            while i < numel {
                data.push(toFloat(parse_int(
                    &next_word(&spec, &mut pos)))
                    / 1000000.0);
                i = i + 1;
            }
            names.push(name.slice(0, name.len()));
            shapes.push(shape);
            datas.push(data);
        } else {
            var data: List<String> = [];
            var i = 0;
            while i < numel {
                data.push(next_len_word(&spec, &mut pos));
                i = i + 1;
            }
            str_names.push(name.slice(0, name.len()));
            str_shapes.push(shape);
            str_datas.push(data);
        }
    }
    let parsed = ml_onnx_parse(&bytes);
    print("parse_ok=");
    println(parsed.ok);
    print("parse_error=");
    println(parsed.error);
    let r = ml_onnx_run_with_strings(&parsed, &names,
        &shapes, &datas, &str_names, &str_shapes,
        &str_datas, &wanted);
    print("ok=");
    println(r.ok);
    print("error=");
    println(r.error);
    print("detail=");
    println(r.detail);
    print("is_string=");
    println(r.is_string);
    print("shape=");
    var i = 0;
    while i < r.shape.len() {
        if i > 0 { print(","); }
        print(r.shape[i]);
        i = i + 1;
    }
    println("");
    print("data=");
    i = 0;
    while i < r.data.len() {
        if i > 0 { print(","); }
        print(micro(r.data[i]));
        i = i + 1;
    }
    println("");
    i = 0;
    while i < r.strings.len() {
        print("str=");
        println(r.strings[i]);
        i = i + 1;
    }
    return 0;
}

fn next_word(spec: &String, pos: &mut List<Int>)
        -> String {
    while pos[0] < spec.len()
            && (spec.byte_at(pos[0]) == 32
                || spec.byte_at(pos[0]) == 10) {
        pos[0] = pos[0] + 1;
    }
    let start = pos[0];
    while pos[0] < spec.len()
            && spec.byte_at(pos[0]) != 32
            && spec.byte_at(pos[0]) != 10 {
        pos[0] = pos[0] + 1;
    }
    return spec.slice(start, pos[0]);
}

fn next_len_word(spec: &String, pos: &mut List<Int>)
        -> String {
    while pos[0] < spec.len()
            && (spec.byte_at(pos[0]) == 32
                || spec.byte_at(pos[0]) == 10) {
        pos[0] = pos[0] + 1;
    }
    var len = 0;
    while pos[0] < spec.len()
            && spec.byte_at(pos[0]) != 58 {
        len = len * 10 + spec.byte_at(pos[0]) - 48;
        pos[0] = pos[0] + 1;
    }
    pos[0] = pos[0] + 1;
    let start = pos[0];
    pos[0] = pos[0] + len;
    return spec.slice(start, start + len);
}

fn parse_int(s: &String) -> Int {
    var i = 0;
    var sign = 1;
    if i < s.len() && s.byte_at(i) == 45 {
        sign = 0 - 1;
        i = i + 1;
    }
    var v = 0;
    while i < s.len() {
        v = v * 10 + s.byte_at(i) - 48;
        i = i + 1;
    }
    return sign * v;
}
'''


def spec_text(numeric=(), strings=()):
    parts = []
    for name, shape, values in numeric:
        micro = [str(int(round(v * 1_000_000)))
                 for v in values]
        parts.append(" ".join(
            ["N", name, str(len(shape))]
            + [str(d) for d in shape] + micro))
    for name, shape, values in strings:
        enc = [f"{len(v.encode())}:{v}" for v in values]
        parts.append(" ".join(
            ["S", name, str(len(shape))]
            + [str(d) for d in shape] + enc))
    return "\n".join(parts) + "\n"


def parse_probe(out):
    result = {"strings": []}
    for line in out.splitlines():
        if line.startswith("str="):
            result["strings"].append(line[4:])
        elif "=" in line:
            key, value = line.split("=", 1)
            result[key] = value
    result["shape"] = ([int(x) for x in
                        result["shape"].split(",")]
                       if result.get("shape") else [])
    result["data"] = ([int(x) / 1e6 for x in
                       result["data"].split(",")]
                      if result.get("data") else [])
    return result


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        md_src = (imp(tmp, "markdown.yev")
                  + PROBE_MD.replace(
                      "__CASES__",
                      ", ".join(yev_str(c)
                                for c in MD_CASES))
                  + "\nfn main() -> Int {"
                    " return md_mode(); }\n")
        md_exe = build(md_src, tmp, "probe_md")
        out = run(md_exe)
        got = {}
        for chunk in out.split("md"):
            if "=" in chunk and chunk[:1].isdigit():
                idx, html = chunk.split("=", 1)
                got[int(idx)] = html
        for i, case in enumerate(MD_CASES):
            expected = commonmark.commonmark(case)
            check(got.get(i) == expected,
                  f"md.unicode_flank[{i}] {case!r}",
                  f"got {got.get(i)!r} want {expected!r}")

        onnx_src = (imp(tmp, "ml.yev") + PROBE_ONNX
                    + "\nfn main() -> Int {"
                      " return onnx_mode(); }\n")
        exe = build(onnx_src, tmp, "probe_onnx")
        counter = [0]

        def run_model(model_bytes, wanted, numeric=(),
                      strings=()):
            counter[0] += 1
            mpath = tmp / f"m{counter[0]}.onnx"
            spath = tmp / f"m{counter[0]}.spec"
            mpath.write_bytes(model_bytes)
            spath.write_text(spec_text(numeric, strings))
            return parse_probe(run(
                exe, str(mpath), wanted, str(spath)))

        def expect(label, result, shape, data):
            ok = (result.get("ok") == "true"
                  and result["shape"] == list(shape)
                  and len(result["data"]) == len(data)
                  and all(abs(a - b) < 1e-5 for a, b in
                          zip(result["data"], data)))
            check(ok, label, f"got {result} want "
                             f"{shape} {data}")

        def expect_str(label, result, shape, strings):
            ok = (result.get("ok") == "true"
                  and result.get("is_string") == "true"
                  and result["shape"] == list(shape)
                  and result["strings"] == list(strings))
            check(ok, label, f"got {result} want "
                             f"{shape} {strings}")

        # ---- If with captured outer tensor ----
        then_g = graph(
            [const_node("one", ftensor("one", [], [1.0])),
             node("Add", ["x", "one"], ["y"])],
            [], [], ["y"], "then")
        else_g = graph(
            [const_node("ten", ftensor("ten", [], [10.0])),
             node("Mul", ["x", "ten"], ["y"])],
            [], [], ["y"], "else")
        if_model = model(graph(
            [node("If", ["cond"], ["out"],
                  [attr_graph("then_branch", then_g),
                   attr_graph("else_branch", else_g)])],
            [], ["cond", "x"], ["out"]))
        r = run_model(if_model, "out",
                      numeric=[("cond", [], [1]),
                               ("x", [3], [1, 2, 3])])
        expect("onnx.if.then_capture", r, [3], [2, 3, 4])
        r = run_model(if_model, "out",
                      numeric=[("cond", [], [0]),
                               ("x", [3], [1, 2, 3])])
        expect("onnx.if.else_capture", r, [3],
               [10, 20, 30])

        # ---- If returning string tensors ----
        then_s = graph(
            [const_node("y", stensor("y", [2],
                                     ["yes", "oui"]))],
            [], [], ["y"], "then")
        else_s = graph(
            [const_node("y", stensor("y", [2],
                                     ["no", "non"]))],
            [], [], ["y"], "else")
        if_str = model(graph(
            [node("If", ["cond"], ["out"],
                  [attr_graph("then_branch", then_s),
                   attr_graph("else_branch", else_s)])],
            [], ["cond"], ["out"]))
        r = run_model(if_str, "out",
                      numeric=[("cond", [], [1])])
        expect_str("onnx.if.string_then", r, [2],
                   ["yes", "oui"])
        r = run_model(if_str, "out",
                      numeric=[("cond", [], [0])])
        expect_str("onnx.if.string_else", r, [2],
                   ["no", "non"])

        # ---- Loop: sum + scan outputs, cond via Less ----
        body = graph(
            [node("Add", ["sum_in", "iter"], ["sum_out"]),
             const_node("four", itensor("four", [], [4])),
             node("Less", ["iter", "four"], ["cond_out"])],
            [], ["iter", "cond_in", "sum_in"],
            ["cond_out", "sum_out", "sum_out"], "body")
        loop_model = model(graph(
            [node("Loop", ["M", "cond", "sum0"],
                  ["sum", "history"],
                  [attr_graph("body", body)])],
            [itensor("M", [], [100]),
             btensor("cond", [], [1]),
             ftensor("sum0", [], [0.0])],
            [], ["sum", "history"]))
        r = run_model(loop_model, "sum")
        expect("onnx.loop.sum", r, [], [10])
        r = run_model(loop_model, "history")
        expect("onnx.loop.scan_outputs", r, [5],
               [0, 1, 3, 6, 10])
        # M caps iterations.
        loop_cap = model(graph(
            [node("Loop", ["M", "cond", "sum0"],
                  ["sum", "history"],
                  [attr_graph("body", body)])],
            [itensor("M", [], [2]),
             btensor("cond", [], [1]),
             ftensor("sum0", [], [0.0])],
            [], ["sum", "history"]))
        r = run_model(loop_cap, "history")
        expect("onnx.loop.max_trip_cap", r, [2], [0, 1])
        # cond false at entry: state unchanged.
        loop_skip = model(graph(
            [node("Loop", ["M", "cond", "sum0"],
                  ["sum"],
                  [attr_graph("body", graph(
                      [node("Add", ["sum_in", "iter"],
                            ["sum_out"]),
                       node("Identity", ["cond_in"],
                            ["cond_out"])],
                      [], ["iter", "cond_in", "sum_in"],
                      ["cond_out", "sum_out"], "body"))])],
            [itensor("M", [], [5]),
             btensor("cond", [], [0]),
             ftensor("sum0", [], [7.0])],
            [], ["sum"]))
        r = run_model(loop_skip, "sum")
        expect("onnx.loop.cond_false_entry", r, [], [7])

        # ---- Loop with string loop-carried state ----
        sbody = graph(
            [const_node("b", stensor("b", [1], ["b"])),
             node("Concat", ["s_in", "b"], ["s_out"],
                  [attr_int("axis", 0)]),
             node("Identity", ["cond_in"], ["cond_out"])],
            [], ["iter", "cond_in", "s_in"],
            ["cond_out", "s_out"], "body")
        loop_str = model(graph(
            [node("Loop", ["M", "cond", "s0"], ["s"],
                  [attr_graph("body", sbody)])],
            [itensor("M", [], [3]),
             btensor("cond", [], [1]),
             stensor("s0", [1], ["a"])],
            [], ["s"]))
        r = run_model(loop_str, "s")
        expect_str("onnx.loop.string_state", r, [4],
                   ["a", "b", "b", "b"])

        # ---- Nested If inside Loop ----
        inner_then = graph(
            [const_node("one", ftensor("one", [], [1.0])),
             node("Add", ["acc_in", "one"], ["acc2"])],
            [], [], ["acc2"], "then")
        inner_else = graph(
            [const_node("two", ftensor("two", [], [2.0])),
             node("Add", ["acc_in", "two"], ["acc2"])],
            [], [], ["acc2"], "else")
        nbody = graph(
            [const_node("two_i", itensor("two_i", [], [2])),
             node("Less", ["iter", "two_i"], ["lt"]),
             node("If", ["lt"], ["acc_out"],
                  [attr_graph("then_branch", inner_then),
                   attr_graph("else_branch", inner_else)]),
             const_node("four", itensor("four", [], [4])),
             node("Less", ["iter", "four"], ["cond_out"])],
            [], ["iter", "cond_in", "acc_in"],
            ["cond_out", "acc_out"], "body")
        nested = model(graph(
            [node("Loop", ["M", "cond", "acc0"], ["acc"],
                  [attr_graph("body", nbody)])],
            [itensor("M", [], [100]),
             btensor("cond", [], [1]),
             ftensor("acc0", [], [0.0])],
            [], ["acc"]))
        # iters 0,1 add 1; iters 2,3,4 add 2 -> 8
        r = run_model(nested, "acc")
        expect("onnx.loop.nested_if", r, [], [8])

        # ---- Scan numeric ----
        scan_body = graph(
            [node("Add", ["state_in", "x"], ["state_out"]),
             const_node("two", ftensor("two", [], [2.0])),
             node("Mul", ["x", "two"], ["y"])],
            [], ["state_in", "x"], ["state_out", "y"],
            "body")
        scan_model = model(graph(
            [node("Scan", ["state0", "xs"],
                  ["state", "ys"],
                  [attr_int("num_scan_inputs", 1),
                   attr_graph("body", scan_body)])],
            [ftensor("state0", [], [0.0])],
            ["xs"], ["state", "ys"]))
        xs = [1.0, 2.0, 3.0, 4.0]
        r = run_model(scan_model, "state",
                      numeric=[("xs", [4], xs)])
        expect("onnx.scan.state", r, [],
               [float(np.sum(xs))])
        r = run_model(scan_model, "ys",
                      numeric=[("xs", [4], xs)])
        expect("onnx.scan.outputs", r, [4],
               list(np.array(xs) * 2))

        # ---- Scan axis=1, reverse input direction ----
        scan_body2 = graph(
            [node("Add", ["state_in", "col"],
                  ["state_out"]),
             node("Identity", ["col"], ["y"])],
            [], ["state_in", "col"], ["state_out", "y"],
            "body")
        scan2 = model(graph(
            [node("Scan", ["state0", "xs"],
                  ["state", "ys"],
                  [attr_int("num_scan_inputs", 1),
                   attr_ints("scan_input_axes", [1]),
                   attr_ints("scan_input_directions", [1]),
                   attr_ints("scan_output_axes", [1]),
                   attr_graph("body", scan_body2)])],
            [ftensor("state0", [2], [0.0, 0.0])],
            ["xs"], ["state", "ys"]))
        mat = np.array([[1, 2, 3], [4, 5, 6]], dtype=float)
        r = run_model(scan2, "state",
                      numeric=[("xs", [2, 3],
                                list(mat.ravel()))])
        expect("onnx.scan.axis1_reverse_state", r, [2],
               list(mat.sum(axis=1)))
        r = run_model(scan2, "ys",
                      numeric=[("xs", [2, 3],
                                list(mat.ravel()))])
        expect("onnx.scan.axis1_reverse_outputs", r,
               [2, 3], list(mat[:, ::-1].ravel()))

        # ---- String tensor ops ----
        words = ["alpha", "beta", "gamma", "delta"]
        gather_model = model(graph(
            [node("Gather", ["words", "idx"], ["out"],
                  [attr_int("axis", 0)])],
            [stensor("words", [4], words)],
            ["idx"], ["out"]))
        r = run_model(gather_model, "out",
                      numeric=[("idx", [2], [2, 0])])
        expect_str("onnx.string.gather_initializer", r,
                   [2], ["gamma", "alpha"])

        chain = model(graph(
            [const_node("a", stensor("a", [2, 2],
                                     ["a", "b", "c", "d"])),
             node("Transpose", ["a"], ["t"],
                  [attr_ints("perm", [1, 0])]),
             node("Reshape", ["t", "shape"], ["out"])],
            [itensor("shape", [1], [4])],
            [], ["out"]))
        r = run_model(chain, "out")
        expect_str("onnx.string.transpose_reshape", r,
                   [4], ["a", "c", "b", "d"])

        squeeze_chain = model(graph(
            [node("Unsqueeze", ["s", "axes"], ["u"]),
             node("Flatten", ["u"], ["f"],
                  [attr_int("axis", 0)]),
             node("Squeeze", ["u", "axes"], ["out"])],
            [itensor("axes", [1], [0])],
            [], ["out", "f", "u"],
            ))
        # s supplied as string input
        r = run_model(squeeze_chain, "out",
                      strings=[("s", [2], ["x", "y"])])
        expect_str("onnx.string.squeeze_unsqueeze", r,
                   [2], ["x", "y"])
        r = run_model(squeeze_chain, "u",
                      strings=[("s", [2], ["x", "y"])])
        expect_str("onnx.string.unsqueeze_shape", r,
                   [1, 2], ["x", "y"])

        concat_model = model(graph(
            [node("Concat", ["a", "b"], ["out"],
                  [attr_int("axis", 1)])],
            [], [], ["out"]))
        r = run_model(
            concat_model, "out",
            strings=[("a", [1, 2], ["a", "b"]),
                     ("b", [1, 1], ["c"])])
        expect_str("onnx.string.concat_axis1", r, [1, 3],
                   ["a", "b", "c"])

        equal_model = model(graph(
            [node("Equal", ["a", "b"], ["out"])],
            [stensor("b", [1], ["x"])], [], ["out"]))
        r = run_model(equal_model, "out",
                      strings=[("a", [3], ["x", "y", "x"])])
        expect("onnx.string.equal_broadcast", r, [3],
               [1, 0, 1])

        cast_from = model(graph(
            [node("Cast", ["s"], ["out"],
                  [attr_int("to", 1)])],
            [], [], ["out"]))
        r = run_model(cast_from, "out",
                      strings=[("s", [3],
                                ["1.5", "-2", "3e2"])])
        expect("onnx.string.cast_to_float", r, [3],
               [1.5, -2, 300])
        cast_to = model(graph(
            [node("Cast", ["x"], ["out"],
                  [attr_int("to", 8)])],
            [], [], ["out"]))
        r = run_model(cast_to, "out",
                      numeric=[("x", [3], [42, 1.5, -7])])
        # Closure27: shortest round-trip float formatting
        # (NumPy astype(str) semantics): 42.0, not 42.
        expect_str("onnx.string.cast_from_numeric", r,
                   [3], ["42.0", "1.5", "-7.0"])

        size_shape = model(graph(
            [node("Size", ["s"], ["size"]),
             node("Shape", ["s"], ["shape"])],
            [], [], ["size", "shape"]))
        r = run_model(size_shape, "size",
                      strings=[("s", [2, 3],
                                ["a"] * 6)])
        expect("onnx.string.size", r, [], [6])
        r = run_model(size_shape, "shape",
                      strings=[("s", [2, 3],
                                ["a"] * 6)])
        expect("onnx.string.shape", r, [2], [2, 3])

        # ---- Comparison / logical / Where ----
        cmp_model = model(graph(
            [node("Less", ["a", "b"], ["lt"]),
             node("GreaterOrEqual", ["a", "b"], ["ge"]),
             node("And", ["lt", "ge"], ["both"]),
             node("Not", ["lt"], ["nlt"]),
             node("Where", ["lt", "a", "b"], ["w"])],
            [], ["a", "b"], ["lt", "ge", "both", "nlt",
                            "w"]))
        a = np.array([1.0, 5.0, 3.0])
        b = np.array([2.0, 5.0, 1.0])
        inputs = [("a", [3], list(a)), ("b", [3], list(b))]
        r = run_model(cmp_model, "lt", numeric=inputs)
        expect("onnx.cmp.less", r, [3],
               list((a < b).astype(float)))
        r = run_model(cmp_model, "ge", numeric=inputs)
        expect("onnx.cmp.greater_or_equal", r, [3],
               list((a >= b).astype(float)))
        r = run_model(cmp_model, "both", numeric=inputs)
        expect("onnx.cmp.and", r, [3],
               list(((a < b) & (a >= b)).astype(float)))
        r = run_model(cmp_model, "nlt", numeric=inputs)
        expect("onnx.cmp.not", r, [3],
               list((~(a < b)).astype(float)))
        r = run_model(cmp_model, "w", numeric=inputs)
        expect("onnx.cmp.where", r, [3],
               list(np.where(a < b, a, b)))

        # ---- Fail closed ----
        bad_branch = model(graph(
            [node("If", ["cond"], ["out"],
                  [attr_graph("then_branch", graph(
                      [node("NoSuchOp", ["x"], ["y"])],
                      [], [], ["y"], "then")),
                   attr_graph("else_branch", else_g)])],
            [], ["cond", "x"], ["out"]))
        r = run_model(bad_branch, "out",
                      numeric=[("cond", [], [1]),
                               ("x", [1], [1])])
        check(r.get("ok") == "false"
              and r.get("error") == "3",
              "onnx.if.unknown_op_fails_closed", str(r))
        missing_branch = model(graph(
            [node("If", ["cond"], ["out"],
                  [attr_graph("then_branch", then_g)])],
            [], ["cond", "x"], ["out"]))
        r = run_model(missing_branch, "out",
                      numeric=[("cond", [], [0]),
                               ("x", [1], [1])])
        check(r.get("ok") == "false"
              and r.get("error") == "5",
              "onnx.if.missing_branch_fails_closed", str(r))
        string_add = model(graph(
            [node("Add", ["a", "b"], ["out"])],
            [], [], ["out"]))
        r = run_model(string_add, "out",
                      strings=[("a", [1], ["x"]),
                               ("b", [1], ["y"])])
        check(r.get("ok") == "false"
              and r.get("error") == "3",
              "onnx.string.add_fails_closed", str(r))
        bad_cast = model(graph(
            [node("Cast", ["s"], ["out"],
                  [attr_int("to", 1)])],
            [], [], ["out"]))
        r = run_model(bad_cast, "out",
                      strings=[("s", [1], ["abc"])])
        check(r.get("ok") == "false"
              and r.get("error") == "4",
              "onnx.string.bad_cast_fails_closed", str(r))
        # String tensor with wrong element count: parse
        # error 3, not a silent truncation.
        bad_tensor = model(graph(
            [node("Identity", ["s"], ["out"])],
            [stensor("s", [3], ["only", "two"])],
            [], ["out"]))
        r = run_model(bad_tensor, "out")
        check(r.get("parse_ok") == "false"
              and r.get("parse_error") == "3",
              "onnx.string.count_mismatch_parse_error",
              str(r))

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks "
          f"passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
