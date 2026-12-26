#!/usr/bin/env python3
"""Closure batch 20 track A (stages 1-3 remainders).

Markdown: strikethrough/highlight/sub/superscript resolve
in the same delimiter stack as emphasis (flanking,
nearest same-run opener, crossing spans nest by stack
order, over-long runs literal) -- exact HTML asserted.
ML/ONNX: sparse tensors (sparse_initializer, Constant
sparse_value, densified + validated), tensor-list /
sparse-tensor-list / string-list attributes, external
data inside control-flow subgraphs, Constant scalar and
plural value_* attributes, training_info counted and
validated -- hand-encoded protobuf against NumPy / hand
references. Blocked tracks untouched: yev.net runtime
UTS #46/DNSSEC, yev.device/media. No new std units.
Sequential; scratch under target/check-tmp unless
TMPDIR is set.
"""
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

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
    ("~~gone~~ and ==hi== H~2~O x^2^",
     "<p><del>gone</del> and <mark>hi</mark> "
     "H<sub>2</sub>O x<sup>2</sup></p>\n"),
    ("*a ~~b* c~~", "<p><em>a ~~b</em> c~~</p>\n"),
    ("~~a *b~~ c*", "<p><del>a *b</del> c*</p>\n"),
    ("**a ~~b** c~~",
     "<p><strong>a ~~b</strong> c~~</p>\n"),
    ("~~a ~~b~~ c~~",
     "<p><del>a <del>b</del> c</del></p>\n"),
    ("~a ~b~ c~",
     "<p><sub>a <sub>b</sub> c</sub></p>\n"),
    ("==a ==b== c==",
     "<p><mark>a <mark>b</mark> c</mark></p>\n"),
    ("^a ^b^ c^",
     "<p><sup>a <sup>b</sup> c</sup></p>\n"),
    ("~~a *b* c~~ and *a ~~b~~ c*",
     "<p><del>a <em>b</em> c</del> and "
     "<em>a <del>b</del> c</em></p>\n"),
    ("x ~~ y ~~ z ~ a ~ == b == ^ c ^",
     "<p>x ~~ y ~~ z ~ a ~ == b == ^ c ^</p>\n"),
    ("a=b=c ~~~x~~~ ^^y^^ ===z===",
     "<p>a=b=c ~~~x~~~ ^^y^^ ===z===</p>\n"),
    ("~~a~ b~~ ~a~~b~ ~~a~~b~~c~~",
     "<p><del>a~ b</del> <sub>a~~b</sub> "
     "<del>a</del>b<del>c</del></p>\n"),
    ("`~~code~~` \\~\\~esc\\~\\~",
     "<p><code>~~code~~</code> ~~esc~~</p>\n"),
    ("(~~a~~) [==b==] ~~c~~.",
     "<p>(<del>a</del>) [<mark>b</mark>] "
     "<del>c</del>.</p>\n"),
    ("==a *b*== ^x _y_^ ~p **q**~",
     "<p><mark>a <em>b</em></mark> "
     "<sup>x <em>y</em></sup> "
     "<sub>p <strong>q</strong></sub></p>\n"),
    ("~~unclosed and ==also ^this ~that",
     "<p>~~unclosed and ==also ^this ~that</p>\n"),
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


def stensor(name, dims, values):
    return tensor(name, dims, 8, strings=values)


def sparse(values_t, indices_t, dims):
    out = ld(1, values_t) + ld(2, indices_t)
    for d in dims:
        out += vi(3, d)
    return out


def ext_tensor(name, dims, location, offset, length):
    out = b""
    for d in dims:
        out += vi(1, d)
    out += vi(2, 1) + ld(8, name)
    for key, value in (("location", location),
                       ("offset", str(offset)),
                       ("length", str(length))):
        out += ld(13, ld(1, key) + ld(2, value))
    out += vi(14, 1)
    return out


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


def graph(nodes, inits, inputs, outputs, sparse_inits=()):
    out = b""
    for n in nodes:
        out += ld(1, n)
    out += ld(2, "g")
    for t in inits:
        out += ld(5, t)
    for i in inputs:
        out += ld(11, ld(1, i))
    for o in outputs:
        out += ld(12, ld(1, o))
    for t in sparse_inits:
        out += ld(15, t)
    return out


def model(graph_bytes, extra=b""):
    return (vi(1, 8) + ld(7, graph_bytes)
            + ld(8, vi(2, 18)) + extra)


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

fn onnx_mode() -> Int {
    let bytes = read_all(arg(1));
    let wanted = arg(2);
    var names: List<String> = ["x"];
    var shapes: List<List<Int>> = [[2, 2]];
    var datas: List<List<Float>> = [[1.0, 2.0, 3.0, 4.0]];
    var parsed = ml_onnx_parse(&bytes);
    if arg(3).len() > 0 {
        var ext_names: List<String> = [arg(3)];
        var ext_contents: List<String> = [read_all(arg(4))];
        parsed = ml_onnx_parse_with_external(
            &bytes, &ext_names, &ext_contents);
    }
    print("parse_ok=");
    println(parsed.ok);
    print("parse_error=");
    println(parsed.error);
    print("training=");
    println(parsed.training_info_count);
    var ni = 0;
    while ni < parsed.nodes.len() {
        print("const_list=");
        print(parsed.nodes[ni].const_list_shapes.len());
        var ci = 0;
        while ci < parsed.nodes[ni].const_list_datas.len() {
            print(":");
            var di = 0;
            while di < parsed.nodes[ni].const_list_datas[ci].len() {
                if di > 0 { print(","); }
                print(micro(parsed.nodes[ni].const_list_datas[ci][di]));
                di = di + 1;
            }
            ci = ci + 1;
        }
        println("");
        ni = ni + 1;
    }
    var no_names: List<String> = [];
    var no_shapes: List<List<Int>> = [];
    var no_datas: List<List<String>> = [];
    let r = ml_onnx_run_with_strings(&parsed, &names,
        &shapes, &datas, &no_names, &no_shapes,
        &no_datas, &wanted);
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
'''


def parse_probe(out):
    result = {"const_list": []}
    for line in out.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            if key == "const_list":
                result["const_list"].append(value)
            elif key == "str":
                result.setdefault("strings", []).append(value)
            elif key == "shape":
                result[key] = ([int(v) for v in
                                value.split(",")]
                               if value else [])
            elif key == "data":
                result[key] = ([int(v) / 1e6 for v in
                                value.split(",")]
                               if value else [])
            else:
                result[key] = value
    return result


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as tmp_s:
        tmp = Path(tmp_s)
        cases = ", ".join(yev_str(c + "\n")
                          for c, _ in MD_CASES)
        md_src = (imp(tmp, "markdown.yev")
                  + PROBE_MD.replace("__CASES__", cases)
                  + "\nfn main() -> Int {"
                    " return md_mode(); }\n")
        md_exe = build(md_src, tmp, "probe_md")
        out = run(md_exe)
        got = {}
        for chunk in out.split("md"):
            if "=" in chunk and chunk[:1].isdigit():
                idx, html = chunk.split("=", 1)
                got[int(idx)] = html
        for i, (case, expected) in enumerate(MD_CASES):
            check(got.get(i) == expected,
                  f"md.delim_stack[{i}] {case!r}",
                  f"got {got.get(i)!r} want {expected!r}")

        onnx_src = (imp(tmp, "ml.yev") + PROBE_ONNX
                    + "\nfn main() -> Int {"
                      " return onnx_mode(); }\n")
        exe = build(onnx_src, tmp, "probe_onnx")
        counter = [0]

        def run_model(model_bytes, wanted="y",
                      ext_name="", ext_bytes=b""):
            counter[0] += 1
            mpath = tmp / f"m{counter[0]}.onnx"
            epath = tmp / f"m{counter[0]}.bin"
            mpath.write_bytes(model_bytes)
            epath.write_bytes(ext_bytes)
            return parse_probe(run(
                exe, str(mpath), wanted, ext_name,
                str(epath)))

        def expect(label, result, shape, data):
            ok = (result.get("ok") == "true"
                  and result.get("shape") == list(shape)
                  and len(result.get("data", [])) == len(data)
                  and all(abs(a - b) < 1e-5 for a, b in
                          zip(result["data"], data)))
            check(ok, label, f"got {result} want "
                             f"{shape} {data}")

        def expect_parse_error(label, result, code):
            check(result.get("parse_ok") == "false"
                  and result.get("parse_error") == str(code),
                  label, f"got {result}")

        # Sparse initializer 2-D: [[0,5],[0,0]] + x.
        sp = sparse(ftensor("w", [1], [5.0]),
                    itensor("wi", [1, 2], [0, 1]), [2, 2])
        g = graph([node("Add", ["x", "w"], ["y"])],
                  [], ["x"], ["y"], sparse_inits=[sp])
        expect("onnx.sparse_initializer_2d",
               run_model(model(g)), [2, 2],
               [1.0, 7.0, 3.0, 4.0])

        # Sparse rank-1 indices [nnz], duplicate last wins:
        # dense [0,0,9,0] via Identity.
        sp = sparse(ftensor("w", [3], [5.0, 7.0, 9.0]),
                    itensor("wi", [3], [2, 0, 2]), [4])
        g = graph([node("Identity", ["w"], ["y"])],
                  [], [], ["y"], sparse_inits=[sp])
        expect("onnx.sparse_1d_duplicate_last",
               run_model(model(g)), [4],
               [7.0, 0.0, 9.0, 0.0])

        # Out-of-range / mismatched / string sparse: error 3.
        sp = sparse(ftensor("w", [1], [5.0]),
                    itensor("wi", [1, 2], [0, 2]), [2, 2])
        g = graph([node("Identity", ["w"], ["y"])],
                  [], [], ["y"], sparse_inits=[sp])
        expect_parse_error("onnx.sparse_index_range",
                           run_model(model(g)), 3)
        sp = sparse(ftensor("w", [2], [5.0, 6.0]),
                    itensor("wi", [1, 2], [0, 1]), [2, 2])
        g = graph([node("Identity", ["w"], ["y"])],
                  [], [], ["y"], sparse_inits=[sp])
        expect_parse_error("onnx.sparse_index_count",
                           run_model(model(g)), 3)
        sp = sparse(stensor("w", [1], ["a"]),
                    itensor("wi", [1], [0]), [3])
        g = graph([node("Identity", ["w"], ["y"])],
                  [], [], ["y"], sparse_inits=[sp])
        expect_parse_error("onnx.sparse_string_values",
                           run_model(model(g)), 3)

        # Constant sparse_value (attribute field 22).
        sp = sparse(ftensor("w", [2], [3.0, 4.0]),
                    itensor("wi", [2, 2], [1, 0, 0, 1]),
                    [2, 2])
        attr = ld(1, "sparse_value") + ld(22, sp)
        g = graph([node("Constant", [], ["y"], [attr])],
                  [], [], ["y"])
        expect("onnx.constant_sparse_value",
               run_model(model(g)), [2, 2],
               [0.0, 4.0, 3.0, 0.0])

        # Tensor-list + sparse-list + string-list attrs on
        # an Identity node: parsed, kept in order, run ok.
        attrs = [
            ld(1, "tensors")
            + ld(10, ftensor("a", [2], [1.5, 2.5]))
            + ld(10, ftensor("b", [1], [3.5])),
            ld(1, "sparse_tensors") + ld(23, sparse(
                ftensor("c", [1], [8.0]),
                itensor("ci", [1], [1]), [3])),
            ld(1, "labels") + ld(9, "one") + ld(9, "two"),
        ]
        g = graph([node("Identity", ["x"], ["y"], attrs)],
                  [], ["x"], ["y"])
        r = run_model(model(g))
        expect("onnx.tensor_list_attrs_run", r, [2, 2],
               [1.0, 2.0, 3.0, 4.0])
        check(r["const_list"] == ["3:1500000,2500000"
                                  ":3500000"
                                  ":0,8000000,0"],
              "onnx.tensor_list_attrs_kept", f"got {r}")

        # External data inside an If subgraph: branch
        # initializer lives in the caller's file.
        ext_bytes = struct.pack("<4f", 10.0, 20.0, 30.0,
                                40.0)
        branch = graph(
            [node("Add", ["x", "w"], ["y"])],
            [ext_tensor("w", [2, 2], "weights.bin", 0, 16)],
            [], ["y"])
        else_branch = graph(
            [node("Identity", ["x"], ["y"])], [], [], ["y"])
        if_node = node("If", ["cond"], ["y"], [
            ld(1, "then_branch") + ld(6, branch),
            ld(1, "else_branch") + ld(6, else_branch)])
        g = graph([if_node],
                  [tensor("cond", [], 9, ints=[1])],
                  ["x"], ["y"])
        expect("onnx.external_in_subgraph",
               run_model(model(g), ext_name="weights.bin",
                         ext_bytes=ext_bytes),
               [2, 2], [11.0, 22.0, 33.0, 44.0])
        r = run_model(model(g))
        check(r.get("ok") == "false"
              and r.get("error") == "3",
              "onnx.external_in_subgraph_missing", f"got {r}")

        # Sparse initializer inside a subgraph.
        sp = sparse(ftensor("w", [1], [100.0]),
                    itensor("wi", [1, 2], [1, 1]), [2, 2])
        branch = graph([node("Add", ["x", "w"], ["y"])],
                       [], [], ["y"], sparse_inits=[sp])
        if_node = node("If", ["cond"], ["y"], [
            ld(1, "then_branch") + ld(6, branch),
            ld(1, "else_branch") + ld(6, else_branch)])
        g = graph([if_node],
                  [tensor("cond", [], 9, ints=[1])],
                  ["x"], ["y"])
        expect("onnx.sparse_in_subgraph",
               run_model(model(g)), [2, 2],
               [1.0, 2.0, 3.0, 104.0])

        # training_info: two entries counted, graph runs;
        # malformed entry is parse error 1.
        g = graph([node("Identity", ["x"], ["y"])],
                  [], ["x"], ["y"])
        ti = ld(10, ld(1, graph([], [], [], []))
                + ld(2, graph([], [], [], [])))
        r = run_model(model(g, extra=ti + ti))
        expect("onnx.training_info_runs", r, [2, 2],
               [1.0, 2.0, 3.0, 4.0])
        check(r.get("training") == "2",
              "onnx.training_info_count", f"got {r}")
        bad_ti = ld(10, b"\x0a\x05\x01")  # truncated field
        expect_parse_error(
            "onnx.training_info_malformed",
            run_model(model(g, extra=bad_ti)), 1)

        # Constant scalar / plural value_* attributes.
        const_cases = [
            ("value_float",
             ld(1, "value_float")
             + tag(2, 5) + struct.pack("<f", 2.5),
             [], [2.5], None),
            ("value_int", ld(1, "value_int") + vi(3, 7),
             [], [7.0], None),
            ("value_string",
             ld(1, "value_string") + ld(4, "hello"),
             [], [], ["hello"]),
            ("value_floats",
             ld(1, "value_floats") + ld(
                 7, struct.pack("<2f", 1.5, -2.5)),
             [2], [1.5, -2.5], None),
            ("value_ints",
             ld(1, "value_ints")
             + ld(8, varint(3) + varint(-4)),
             [2], [3.0, -4.0], None),
            ("value_strings",
             ld(1, "value_strings")
             + ld(9, "a") + ld(9, "b"),
             [2], [], ["a", "b"]),
        ]
        for label, attr, shape, data, strings in const_cases:
            g = graph([node("Constant", [], ["y"], [attr])],
                      [], [], ["y"])
            r = run_model(model(g))
            if strings is None:
                expect(f"onnx.constant_{label}", r, shape,
                       data)
            else:
                check(r.get("ok") == "true"
                      and r.get("is_string") == "true"
                      and r.get("shape") == shape
                      and r.get("strings") == strings,
                      f"onnx.constant_{label}", f"got {r}")

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
