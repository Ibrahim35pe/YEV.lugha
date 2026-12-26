#!/usr/bin/env python3
"""Closure batch 16 track A (stages 1-3 remainders).

YAML: recursive/shared anchors via the node-graph API
(PyYAML identity reference), merge expansion, graph dump
re-parse, multiline explicit keys. Markdown: reference
definitions in list items / blockquotes (CommonMark
reference), paragraph-continuation definitions stay text,
tabs preserved in code. Template: cycler/joiner/lipsum,
{% do %} write-back, namespace mutation through a macro,
custom filters/tests as expressions, Unicode case filters
(Jinja2 reference where it agrees). ML: ONNX
ConvTranspose, NonMaxSuppression, GatherND, ScatterND,
OneHot, RoiAlign and Resize antialias (NumPy references,
hand-encoded protobuf). LSP: hover through a generic call
whose parameter binds from the expected return type
(unit-tested in src/lsp.rs as well). Registry web UI and
completed-install counts are unit-tested in src/tools.rs;
Studio drag reparenting is in studio/src/ui.html over the
existing validated reparent op (studio cargo tests).
Blocked tracks untouched: yev.net runtime UTS #46/DNSSEC,
yev.device/media (JPEG stays named there).
"""
import json
import math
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

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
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
            f"build {name} failed:\n{result.stdout}{result.stderr}")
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
            f"run {exe} {args} failed:\n{result.stdout}{result.stderr}")
    return result.stdout


FORMATS_PROBE = r'''
fn show(label: String, r: Result<String, String>) -> Int {
    print(label);
    print("=");
    match r {
        Ok(v) => { println(v); },
        Err(e) => { println("ERR " + e); }
    };
    return 0;
}

fn formats_mode() -> Int {
    var ctx = tpl_map();
    show("cycler", tpl_render(
        &"{% set c = cycler('a','b','c') %}{{ c.current }}{{ c.next() }}{{ c.next() }}{{ c.next() }}{% set r = c.reset() %}{{ c.current }}",
        &ctx));
    show("joiner", tpl_render(
        &"{% set j = joiner('|') %}{% for i in [1,2,3] %}{{ j() }}{{ i }}{% endfor %}",
        &ctx));
    show("do", tpl_render(
        &"{% set xs = [] %}{% do xs.append(1) %}{% do xs.extend([2,3]) %}{{ xs | join(',') }}",
        &ctx));
    show("do_update", tpl_render(
        &"{% set m = dict(a=1) %}{% do m.update(dict(b=2)) %}{{ m.a }}{{ m.b }}",
        &ctx));
    show("ns_macro", tpl_render(
        &"{% set ns = namespace(n=0) %}{% macro inc(ns) %}{% set ns.n = ns.n + 1 %}{% endmacro %}{{ inc(ns) }}{{ inc(ns) }}{{ ns.n }}",
        &ctx));
    show("case", tpl_render(
        &"{{ 'héllo Ωμέγα привет' | upper }}|{{ 'HÉLLO ΩΜΈΓΑ' | lower }}",
        &ctx));
    var filters: List<TplFile> = [
        tpl_custom_def(&"shout", &"value ~ args[0]"),
        tpl_custom_def(&"twice", &"value * 2 + kwargs.bonus")];
    var tests: List<TplFile> = [
        tpl_custom_def(&"big", &"value > args[0]")];
    var no_tpl: List<TplFile> = [];
    show("custom", tpl_render_custom(
        &"{{ 'hi' | shout('!') }} {{ 20 | twice(bonus=2) }} {% if 5 is big(3) %}yes{% endif %}",
        &ctx, &no_tpl, &filters, &tests));
    show("custom_unknown", tpl_render_custom(
        &"{{ 'hi' | nosuch }}", &ctx, &no_tpl, &filters, &tests));
    show("lipsum", tpl_render(
        &"{{ lipsum(2, false, 3, 3) }}", &ctx));
    show("lipsum_html", tpl_render(
        &"{{ lipsum(1, true, 2, 2) }}", &ctx));

    match yaml_parse_graph(&"&a\nname: root\nself: *a\nkids: [*a, *a]\n") {
        Ok(g) => {
            print("yaml_graph=");
            print(yaml_graph_dump(&g));
            print("yaml_recursive=");
            println(yaml_graph_is_recursive(&g));
            print("yaml_nodes=");
            println(g.nodes.len());
            match yaml_graph_to_value(&g) {
                Ok(v) => println("yaml_expand=ok?!"),
                Err(e) => println("yaml_expand=err")
            };
            match yaml_parse_graph(&yaml_graph_dump(&g)) {
                Ok(g2) => {
                    print("yaml_reparse_recursive=");
                    println(yaml_graph_is_recursive(&g2));
                },
                Err(e) => println("yaml_reparse=ERR " + e)
            };
        },
        Err(e) => println("yaml_graph=ERR " + e)
    };
    match yaml_parse_graph(
            &"base: &b {x: 1, y: 2}\nderived: {<<: *b, y: 3}\n") {
        Ok(g) => {
            print("yaml_merge=");
            print(yaml_graph_dump(&g));
            match yaml_graph_to_value(&g) {
                Ok(v) => {
                    print("yaml_merge_value=");
                    print(yaml_dump_flow(&v));
                },
                Err(e) => println("yaml_merge_value=ERR " + e)
            };
        },
        Err(e) => println("yaml_merge=ERR " + e)
    };
    match yaml_parse(&"? a long\n  key here\n: value\n") {
        Ok(v) => {
            print("yaml_multiline_key=");
            print(yaml_dump_flow(&v));
        },
        Err(e) => println("yaml_multiline_key=ERR " + e)
    };
    match yaml_parse(&"? |\n  block key\n: v\n") {
        Ok(v) => {
            print("yaml_block_key=");
            print(yaml_dump_flow(&v));
        },
        Err(e) => println("yaml_block_key=ERR " + e)
    };
    match yaml_parse(&"&a {self: *a}\n") {
        Ok(v) => println("yaml_tree_recursive=ok?!"),
        Err(e) => println("yaml_tree_recursive=err")
    };

    print("md_list_def=");
    print(md_to_html(&"- [id]: /url\n- [id]\n"));
    print("md_para_def=");
    print(md_to_html(&"- foo\n  [id]: /url\n- [id]\n"));
    print("md_blank_def=");
    print(md_to_html(&"- foo\n\n  [id]: /url\n\n- [id]\n"));
    print("md_quote_list_def=");
    print(md_to_html(&"> - [id]: /url\n> - [id]\n"));
    print("md_tabs=");
    print(md_to_html(
        &"    code\twith tab\n\n```\na\tb\n```\n\n`x\ty` para\ttext\n"));
    return 0;
}

fn micro(v: Float) -> Int {
    if v >= 0.0 {
        return toInt(v * 1000000.0 + 0.5);
    }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}

fn read_or_empty(path: &String) -> String {
    var result = "";
    match read_file(path) {
        Ok(data) => { result = data; },
        Err(e) => { result = ""; }
    };
    return result;
}

fn onnx_mode() -> Int {
    let bytes = read_or_empty(&arg(2));
    let spec = read_or_empty(&arg(3));
    var numbers: List<Int> = [];
    var current = 0;
    var sign = 1;
    var in_number = false;
    var i = 0;
    while i <= spec.len() {
        var byte = 32;
        if i < spec.len() {
            byte = spec.byte_at(i);
        }
        if byte >= 48 && byte <= 57 {
            current = current * 10 + (byte - 48);
            in_number = true;
        } else if byte == 45 {
            sign = 0 - 1;
            in_number = true;
        } else if in_number {
            numbers.push(sign * current);
            current = 0;
            sign = 1;
            in_number = false;
        }
        i = i + 1;
    }
    let rank = numbers[0];
    var shape: List<Int> = [];
    i = 0;
    while i < rank {
        shape.push(numbers[1 + i]);
        i = i + 1;
    }
    let count = numbers[1 + rank];
    var data: List<Float> = [];
    i = 0;
    while i < count {
        data.push(toFloat(numbers[2 + rank + i]) / 1000000.0);
        i = i + 1;
    }
    let names: List<String> = ["X"];
    let shapes: List<List<Int>> = [shape];
    let datas: List<List<Float>> = [data];
    let model = ml_onnx_parse(&bytes);
    let result = ml_onnx_run_output(
        &model, &names, &shapes, &datas, &"Y");
    print("onnx ");
    print(result.ok); print(" ");
    print(result.error); print(" ");
    println(result.detail);
    print("shape");
    i = 0;
    while i < result.shape.len() {
        print(" ");
        print(result.shape[i]);
        i = i + 1;
    }
    println("");
    print("data");
    i = 0;
    while i < result.data.len() {
        print(" ");
        print(micro(result.data[i]));
        i = i + 1;
    }
    println("");
    return 0;
}

fn main() -> Int {
    if arg(1) == "onnx" {
        return onnx_mode();
    }
    return formats_mode();
}
'''


def formats_checks(exe, tmp):
    out = run(exe, "formats")
    lines = {}
    current = None
    for line in out.splitlines():
        if "=" in line and not line.startswith((" ", "<", "-", "{", "&")):
            key, _, rest = line.partition("=")
            if key.replace("_", "").isalnum() and " " not in key:
                current = key
                lines[key] = rest
                continue
        if current:
            lines[current] += "\n" + line

    # Jinja2 references.
    try:
        import jinja2
        env = jinja2.Environment(
            extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols"])
        check(lines.get("cycler") == env.from_string(
            "{% set c = cycler('a','b','c') %}{{ c.current }}"
            "{{ c.next() }}{{ c.next() }}{{ c.next() }}"
            "{% set r = c.reset() %}{{ c.current }}").render(),
            "template: cycler matches Jinja2", lines.get("cycler"))
        check(lines.get("joiner") == env.from_string(
            "{% set j = joiner('|') %}{% for i in [1,2,3] %}"
            "{{ j() }}{{ i }}{% endfor %}").render(),
            "template: joiner matches Jinja2", lines.get("joiner"))
        check(lines.get("do") == env.from_string(
            "{% set xs = [] %}{% do xs.append(1) %}"
            "{% do xs.extend([2,3]) %}{{ xs | join(',') }}").render(),
            "template: do append/extend matches Jinja2",
            lines.get("do"))
        check(lines.get("ns_macro") == env.from_string(
            "{% set ns = namespace(n=0) %}"
            "{% macro inc(ns) %}{% set ns.n = ns.n + 1 %}"
            "{% endmacro %}{{ inc(ns) }}{{ inc(ns) }}"
            "{{ ns.n }}").render(),
            "template: namespace through macro matches Jinja2",
            lines.get("ns_macro"))
        check(lines.get("case") == env.from_string(
            "{{ 'héllo Ωμέγα привет' | upper }}|"
            "{{ 'HÉLLO ΩΜΈΓΑ' | lower }}").render(),
            "template: Unicode case filters match Jinja2",
            lines.get("case"))
    except ImportError:
        check(lines.get("cycler") == "abcaa", "template: cycler")
        check(lines.get("joiner") == "1|2|3", "template: joiner")
        check(lines.get("do") == "1,2,3", "template: do")
        check(lines.get("ns_macro") == "2",
              "template: namespace through macro")
    check(lines.get("do_update") == "12",
          "template: do mapping update", lines.get("do_update"))
    check(lines.get("custom") == "hi! 42 yes",
          "template: custom filter/test expressions",
          lines.get("custom"))
    check("ERR" in lines.get("custom_unknown", "")
          and "nosuch" in lines["custom_unknown"],
          "template: unknown filter still errors by name",
          lines.get("custom_unknown"))
    check(lines.get("lipsum", "").count(".") == 2
          and "Lorem" in lines["lipsum"],
          "template: lipsum paragraphs", lines.get("lipsum"))
    check(lines.get("lipsum_html", "").startswith("<p>Lorem")
          and lines["lipsum_html"].endswith("</p>"),
          "template: lipsum html", lines.get("lipsum_html"))

    # PyYAML references.
    try:
        import yaml
        doc = yaml.safe_load("&a\nname: root\nself: *a\nkids: [*a, *a]\n")
        check(doc["self"] is doc and doc["kids"][0] is doc,
              "yaml: PyYAML recursive identity (reference)")
        check(yaml.safe_load("? a long\n  key here\n: value\n")
              == {"a long key here": "value"},
              "yaml: PyYAML multiline key (reference)")
    except ImportError:
        pass
    check(lines.get("yaml_graph", "").strip()
          == "&a0 {name: root, self: *a0, kids: [*a0, *a0]}",
          "yaml: recursive graph dump", lines.get("yaml_graph"))
    check(lines.get("yaml_recursive") == "true",
          "yaml: graph is recursive")
    check(lines.get("yaml_expand") == "err",
          "yaml: recursive graph refuses tree expansion")
    check(lines.get("yaml_reparse_recursive") == "true",
          "yaml: graph dump re-parses recursive")
    check(lines.get("yaml_merge_value", "").strip()
          == "{base: {x: 1, y: 2}, derived: {y: 3, x: 1}}",
          "yaml: graph merge expansion",
          lines.get("yaml_merge_value"))
    check(lines.get("yaml_multiline_key", "").strip()
          == "{a long key here: value}",
          "yaml: multiline plain explicit key",
          lines.get("yaml_multiline_key"))
    check("block key" in lines.get("yaml_block_key", ""),
          "yaml: block-scalar explicit key",
          lines.get("yaml_block_key"))
    check(lines.get("yaml_tree_recursive") == "err",
          "yaml: tree API still errors on recursion")

    # CommonMark references.
    cases = {
        "md_list_def": "- [id]: /url\n- [id]\n",
        "md_para_def": "- foo\n  [id]: /url\n- [id]\n",
        "md_blank_def": "- foo\n\n  [id]: /url\n\n- [id]\n",
        "md_quote_list_def": "> - [id]: /url\n> - [id]\n",
        "md_tabs": "    code\twith tab\n\n```\na\tb\n```\n\n"
                   "`x\ty` para\ttext\n",
    }
    try:
        import commonmark
        for key, doc in cases.items():
            want = commonmark.commonmark(doc).rstrip("\n")
            got = lines.get(key, "").rstrip("\n")
            check(got == want, f"markdown: {key} matches CommonMark",
                  f"got {got!r} want {want!r}")
    except ImportError:
        check("/url" in lines.get("md_list_def", ""),
              "markdown: list-item ref def collected")
        check("\t" in lines.get("md_tabs", ""),
              "markdown: tabs preserved in code")


# --- ONNX ---------------------------------------------------

def varint(v):
    out = b""
    v &= (1 << 64) - 1
    while True:
        byte = v & 0x7F
        v >>= 7
        if v:
            out += bytes([byte | 0x80])
        else:
            return out + bytes([byte])


def field_len(num, payload):
    return varint((num << 3) | 2) + varint(len(payload)) + payload


def field_str(num, s):
    return field_len(num, s.encode())


def field_var(num, v):
    return varint((num << 3) | 0) + varint(v)


def tensor_f32(name, dims, values):
    raw = struct.pack(f"<{len(values)}f", *values)
    body = b"".join(field_var(1, d) for d in dims)
    body += field_var(2, 1)
    body += field_str(8, name)
    body += field_len(9, raw)
    return body


def tensor_i64(name, dims, values):
    raw = struct.pack(f"<{len(values)}q", *values)
    body = b"".join(field_var(1, d) for d in dims)
    body += field_var(2, 7)
    body += field_str(8, name)
    body += field_len(9, raw)
    return body


def attr_int(name, v):
    return field_str(1, name) + field_var(3, v) + field_var(20, 2)


def attr_ints(name, values):
    body = field_str(1, name)
    body += b"".join(field_var(8, v) for v in values)
    return body + field_var(20, 7)


def attr_float(name, v):
    return (field_str(1, name)
            + varint((2 << 3) | 5) + struct.pack("<f", v)
            + field_var(20, 1))


def attr_string(name, v):
    return field_str(1, name) + field_str(4, v) + field_var(20, 3)


def node(op, inputs, outputs, attrs=()):
    body = b"".join(field_str(1, i) for i in inputs)
    body += b"".join(field_str(2, o) for o in outputs)
    body += field_str(4, op)
    body += b"".join(field_len(5, a) for a in attrs)
    return body


def model(nodes, initializers, outputs=("Y",)):
    graph = b"".join(field_len(1, n) for n in nodes)
    graph += field_str(2, "g")
    graph += b"".join(field_len(5, t) for t in initializers)
    graph += field_len(11, field_str(1, "X"))
    for output in outputs:
        graph += field_len(12, field_str(1, output))
    return (field_var(1, 8) + field_len(7, graph)
            + field_len(8, field_var(2, 13)))


def run_onnx(exe, tmp, name, model_bytes, shape, data):
    model_path = tmp / f"{name}.onnx"
    model_path.write_bytes(model_bytes)
    spec = " ".join(
        [str(len(shape))] + [str(d) for d in shape]
        + [str(len(data))]
        + [str(round(v * 1e6)) for v in data])
    spec_path = tmp / f"{name}.spec"
    spec_path.write_text(spec)
    out = run(exe, "onnx", str(model_path), str(spec_path))
    parsed = {}
    for line in out.splitlines():
        parts = line.split()
        if parts:
            parsed[parts[0]] = parts[1:]
    ok = parsed["onnx"][0] == "true"
    error = int(parsed["onnx"][1])
    out_shape = [int(v) for v in parsed.get("shape", [])]
    out_data = np.array(
        [int(v) / 1e6 for v in parsed.get("data", [])])
    return ok, error, out_shape, out_data


def expect_onnx(exe, tmp, name, model_bytes, shape, data,
                expected, label, tol=2e-5):
    ok, error, out_shape, out_data = run_onnx(
        exe, tmp, name, model_bytes, shape, data)
    expected = np.asarray(expected, dtype=float)
    good = (ok and out_shape == list(expected.shape)
            and out_data.size == expected.size
            and np.allclose(out_data, expected.ravel(),
                            atol=tol, rtol=1e-4))
    check(good, label,
          f"ok={ok} err={error} shape={out_shape} "
          f"data={out_data} want {expected.shape} "
          f"{expected.ravel()}")


def onnx_checks(exe, tmp):
    rng = np.random.default_rng(16)

    # ConvTranspose: stride 2, pads, output_padding, bias.
    x = rng.normal(size=(1, 2, 3, 3))
    w = rng.normal(size=(2, 3, 2, 2))  # [Cin, Cout, kh, kw]
    bias = rng.normal(size=(3,))
    strides, pads, out_pad = (2, 2), (1, 1, 1, 1), (1, 0)
    out_h = 2 * (3 - 1) + out_pad[0] + 2 - 2
    out_w = 2 * (3 - 1) + out_pad[1] + 2 - 2
    want = np.zeros((1, 3, out_h, out_w))
    for ic in range(2):
        for iy in range(3):
            for ix in range(3):
                for oc in range(3):
                    for ky in range(2):
                        for kx in range(2):
                            oy = iy * 2 - pads[0] + ky
                            ox = ix * 2 - pads[1] + kx
                            if 0 <= oy < out_h and 0 <= ox < out_w:
                                want[0, oc, oy, ox] += (
                                    x[0, ic, iy, ix]
                                    * w[ic, oc, ky, kx])
    want += bias[None, :, None, None]
    expect_onnx(
        exe, tmp, "conv_transpose",
        model([node("ConvTranspose", ["X", "W", "B"], ["Y"],
                    [attr_ints("strides", strides),
                     attr_ints("pads", pads),
                     attr_ints("output_padding", out_pad)])],
              [tensor_f32("W", list(w.shape), w.ravel()),
               tensor_f32("B", [3], bias)]),
        list(x.shape), x.ravel().tolist(), want,
        "onnx: ConvTranspose stride/pads/output_padding/bias")

    # NonMaxSuppression.
    boxes = np.array([[[0, 0, 10, 10], [1, 1, 11, 11],
                       [20, 20, 30, 30], [21, 21, 31, 31]]],
                     dtype=float)
    scores = np.array([[[0.9, 0.8, 0.7, 0.6]]])
    # Boxes are the model input X; scores an initializer.
    expect_onnx(
        exe, tmp, "nms",
        model([node("NonMaxSuppression",
                    ["X", "S", "M", "I", "T"], ["Y"])],
              [tensor_f32("S", list(scores.shape),
                          scores.ravel()),
               tensor_i64("M", [1], [10]),
               tensor_f32("I", [1], [0.5]),
               tensor_f32("T", [1], [0.65])]),
        list(boxes.shape), boxes.ravel().tolist(),
        np.array([[0, 0, 0], [0, 0, 2]], dtype=float),
        "onnx: NonMaxSuppression iou/score thresholds")

    # GatherND / ScatterND / OneHot.
    data = np.arange(12, dtype=float).reshape(3, 4)
    indices = np.array([[0, 1], [2, 3], [1, 0]])
    expect_onnx(
        exe, tmp, "gather_nd",
        model([node("GatherND", ["X", "I"], ["Y"])],
              [tensor_i64("I", list(indices.shape),
                          indices.ravel())]),
        list(data.shape), data.ravel().tolist(),
        data[indices[:, 0], indices[:, 1]],
        "onnx: GatherND")
    updates = np.array([100.0, 200.0, 300.0])
    want = data.copy()
    want[indices[:, 0], indices[:, 1]] += updates
    expect_onnx(
        exe, tmp, "scatter_nd",
        model([node("ScatterND", ["X", "I", "U"], ["Y"],
                    [attr_string("reduction", "add")])],
              [tensor_i64("I", list(indices.shape),
                          indices.ravel()),
               tensor_f32("U", [3], updates)]),
        list(data.shape), data.ravel().tolist(), want,
        "onnx: ScatterND reduction=add")
    idx = np.array([0, 2, 5, -1])
    want = np.zeros((4, 4))
    want[0, 0] = want[1, 2] = 7.0
    want[3, 3] = 7.0
    expect_onnx(
        exe, tmp, "one_hot",
        model([node("OneHot", ["X", "D", "V"], ["Y"])],
              [tensor_i64("D", [1], [4]),
               tensor_f32("V", [2], [0.0, 7.0])]),
        [4], idx.astype(float).tolist(), want,
        "onnx: OneHot off/on, out-of-range, negative")

    # RoiAlign avg, sampling_ratio 2, half_pixel.
    img = np.arange(36, dtype=float).reshape(1, 1, 6, 6)
    rois = np.array([[0.0, 0.0, 4.0, 4.0]])
    # Reference: direct bilinear sampling per the spec.
    def bilinear(yy, xx):
        yy = max(yy, 0.0)
        xx = max(xx, 0.0)
        y0, x0 = int(math.floor(yy)), int(math.floor(xx))
        y1, x1 = min(y0 + 1, 5), min(x0 + 1, 5)
        fy, fx = yy - y0, xx - x0
        return ((img[0, 0, y0, x0] * (1 - fx)
                 + img[0, 0, y0, x1] * fx) * (1 - fy)
                + (img[0, 0, y1, x0] * (1 - fx)
                   + img[0, 0, y1, x1] * fx) * fy)
    want = np.zeros((1, 1, 2, 2))
    x1 = y1 = -0.5
    bin_h = bin_w = 2.0
    for oy in range(2):
        for ox in range(2):
            vals = []
            for gy in range(2):
                for gx in range(2):
                    yy = y1 + oy * bin_h + (gy + 0.5) * bin_h / 2
                    xx = x1 + ox * bin_w + (gx + 0.5) * bin_w / 2
                    vals.append(bilinear(yy, xx))
            want[0, 0, oy, ox] = sum(vals) / len(vals)
    expect_onnx(
        exe, tmp, "roi_align",
        model([node("RoiAlign", ["X", "R", "B"], ["Y"],
                    [attr_int("output_height", 2),
                     attr_int("output_width", 2),
                     attr_int("sampling_ratio", 2)])],
              [tensor_f32("R", list(rois.shape), rois.ravel()),
               tensor_i64("B", [1], [0])]),
        list(img.shape), img.ravel().tolist(), want,
        "onnx: RoiAlign avg half_pixel")

    # Resize antialias downscale 8 -> 2 linear: kernel
    # support widens by 4, weights renormalised.
    row = np.array([[0.0, 10, 20, 30, 40, 50, 60, 70]])
    want = np.zeros((1, 2))
    for o in range(2):
        x = (o + 0.5) / 0.25 - 0.5
        total = weight_sum = 0.0
        for index in range(8):
            t = abs(x - index) / 4.0
            wgt = max(0.0, 1.0 - t)
            total += wgt * row[0, index]
            weight_sum += wgt
        want[0, o] = total / weight_sum
    expect_onnx(
        exe, tmp, "resize_antialias",
        model([node("Resize", ["X", "", "", "S"], ["Y"],
                    [attr_string("mode", "linear"),
                     attr_int("antialias", 1)])],
              [tensor_i64("S", [2], [1, 2])]),
        [1, 8], row.ravel().tolist(), want,
        "onnx: Resize linear antialias downscale")
    # Unknown op still fails closed.
    ok, error, _, _ = run_onnx(
        exe, tmp, "unknown_op",
        model([node("NoSuchOp16", ["X"], ["Y"])], []),
        [1], [1.0])
    check(not ok and error == 3,
          "onnx: unknown op still refused (code 3)",
          f"ok={ok} err={error}")


def lsp_checks(tmp):
    src = (
        "struct Point { x: Int, y: Int }\n"
        "struct Box<T> { value: T }\n"
        "fn empty_box<T>() -> Box<T> {\n"
        "    return Box { value: Point { x: 0, y: 0 } };\n"
        "}\n"
        "fn id_box<T>(b: Box<T>) -> Box<T> { return b; }\n"
        "fn main() -> Int {\n"
        "    let b: Box<Point> = id_box(empty_box());\n"
        "    return b.value.x;\n"
        "}\n")
    path = tmp / "lsp16.yev"
    path.write_text(src)
    uri = path.as_uri()
    proc = subprocess.Popen(
        [str(YEVC), "lsp"], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE)

    def send(payload):
        body = json.dumps(payload).encode()
        proc.stdin.write(
            b"Content-Length: " + str(len(body)).encode()
            + b"\r\n\r\n" + body)
        proc.stdin.flush()

    def read_message():
        length = None
        while True:
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("lsp closed")
            if line in (b"\r\n", b"\n"):
                break
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        return json.loads(proc.stdout.read(length))

    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"processId": None, "rootUri": None,
                         "capabilities": {}}})
        read_message()
        send({"jsonrpc": "2.0", "method": "initialized",
              "params": {}})
        send({"jsonrpc": "2.0",
              "method": "textDocument/didOpen",
              "params": {"textDocument": {
                  "uri": uri, "languageId": "yev",
                  "version": 1, "text": src}}})
        # Hover `b` in `return b.value.x;` (line 8).
        line = src.splitlines()[8]
        col = line.index("b.value")
        send({"jsonrpc": "2.0", "id": 2,
              "method": "textDocument/hover",
              "params": {"textDocument": {"uri": uri},
                         "position": {"line": 8,
                                      "character": col}}})
        while True:
            message = read_message()
            if message.get("id") == 2:
                break
        text = json.dumps(message)
        check("Box<Point>" in text,
              "lsp: hover types expected-return generic chain",
              text[:300])
        send({"jsonrpc": "2.0", "id": 3, "method": "shutdown",
              "params": None})
        read_message()
        send({"jsonrpc": "2.0", "method": "exit"})
    finally:
        proc.kill()


def main():
    if not YEVC.exists():
        print(f"missing {YEVC}; cargo build --release first")
        return 1
    with tempfile.TemporaryDirectory(dir=tmp_parent()) as td:
        tmp = Path(td)
        source = (imp(tmp, "template.yev") + imp(tmp, "yaml.yev")
                  + imp(tmp, "markdown.yev") + imp(tmp, "ml.yev")
                  + FORMATS_PROBE)
        exe = build(source, tmp, "closure16_a")
        formats_checks(exe, tmp)
        onnx_checks(exe, tmp)
        lsp_checks(tmp)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
