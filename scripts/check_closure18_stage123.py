#!/usr/bin/env python3
"""Closure batch 18 track B (stages 1-3 remainders).

Markdown: CommonMark delimiter-stack emphasis (flanking
rules, rule of 3) against the commonmark.py reference.
Template: full Unicode 15.0 case mapping (full mappings,
final sigma, digraph/Georgian titlecase, every script)
against Jinja2. YAML: explicit "? key" dump form for
collection/long keys, round-trip. ML: ONNX external data
(caller-supplied file bytes, offset/length, missing file
fails closed) and sequence tensors (SequenceEmpty/
Construct/Insert/At/Length/Erase, SplitToSequence,
ConcatFromSequence incl. new_axis) against NumPy.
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
from jinja2 import Environment

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC", ROOT / "target" / "release" / "yevc"))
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


MD_CASES = [
    "*a **b* c**", "**a *b** c*", "*a *b c* d*", "a * b * c",
    "*foo *bar**", "*foo **bar** baz*", "***foo** bar*",
    "*foo **bar***", "foo***bar***baz",
    "foo ______bar______ baz", "*foo _bar_ baz*",
    "__foo_ bar_", "*a `*` b*", "*a [b](u) c*",
    "**a**b**c**", "*(*foo*)*", "*foo*bar", "_foo_bar_",
    "a_b_c", "**foo *bar* baz**",
    "*foo **bar *baz* quux**", "****foo****",
    "*foo **bar**", "5_6_78", "пристаням_стремятся_",
    "*a *", "**", "a**b**c", "*foo **bar *baz bim** bam*",
    "**foo **bar baz**", "*foo *bar baz*", "****foo*",
    "*foo****", "**foo*", "*foo**", "***foo***",
    "foo *\\** bar", "*foo **bar** baz* bim",
    "_foo __bar__ baz_", "__foo _bar_ baz__",
    "*a *b* c* d", "**a **b** c**", "x *y* z **w**",
    "*[a](/u) b*", "**[a](/u)**", "*a ![i](/x) b*",
]

TPL_CASES = [
    "straße ﬀ ǳenana ΣΣ Σ σς İı և ΐ",
    "ԵՐԵՒԱՆ երևան ᲐᲑᲒ ႠႡႢ ააბ",
    "ᏸᏹᏺ ᎠᎡᎢ 𐐨𐐩𐐪 𐓘𐓙𐓚",
    "ＡＢＣ ａｂｃ ⒶⒷ ⓐⓑ Ǆǅǆ Ǉǈǉ Ǌǋǌ Ǳǲǳ",
    "ᾈᾉᾊᾋ ἀἁἂἃ ΐΰ ΪΫ ᾱᾲᾳ",
    "Ґґ Ғғ Ққ Ңң Үү Ұұ Һһ Әә Өө",
    "hello-world (foo) [bar] {baz} <qux> 2abc",
    "ΑΣ ΑΣΑ ΣΑΣ οδυσσεύς Σ",
    "ﬁle ﬂag ﬀ ﬃ ﬄ ﬅ ﬆ ŉ ǰ",
    "ǈubǉana ǅenana ſmall Kelvin Ångström",
]


def formats_probe():
    md = ",\n        ".join(yev_str(c) for c in MD_CASES)
    tpl = ",\n        ".join(yev_str(c) for c in TPL_CASES)
    return r'''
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
    let md_cases: List<String> = [
        __MD__];
    var i = 0;
    while i < md_cases.len() {
        print("md");
        print(i);
        print("=");
        print(md_to_html(&md_cases[i]));
        i = i + 1;
    }
    let tpl_cases: List<String> = [
        __TPL__];
    i = 0;
    while i < tpl_cases.len() {
        var ctx = tpl_map();
        tpl_map_put(&mut ctx, &"s",
            tpl_string(&tpl_cases[i]));
        print("tpl");
        print(i);
        print("=");
        show("", tpl_render(
            &"{{ s|upper }}|{{ s|lower }}|{{ s|title }}|{{ s|capitalize }}",
            &ctx));
        i = i + 1;
    }
    match yaml_parse(&"? [a, b]\n: 1\n? {x: 1}\n: {y: 2}\nplain: 3\n") {
        Ok(v) => {
            print("yaml_complex=");
            print(yaml_dump(&v));
            let dumped1 = yaml_dump(&v);
            match yaml_parse(&dumped1) {
                Ok(v2) => {
                    print("yaml_complex_roundtrip=");
                    println(yaml_equals(&v, &v2));
                },
                Err(e) => println("yaml_complex_roundtrip=ERR " + e)
            };
        },
        Err(e) => println("yaml_complex=ERR " + e)
    };
    match yaml_parse(&"- ? [k]\n  : [1, 2]\n- plain\n") {
        Ok(v) => {
            print("yaml_nested_complex=");
            print(yaml_dump(&v));
            let dumped1 = yaml_dump(&v);
            match yaml_parse(&dumped1) {
                Ok(v2) => {
                    print("yaml_nested_roundtrip=");
                    println(yaml_equals(&v, &v2));
                },
                Err(e) => println("yaml_nested_roundtrip=ERR " + e)
            };
        },
        Err(e) => println("yaml_nested_complex=ERR " + e)
    };
    var long_key = "";
    var n = 0;
    while n < 1100 {
        long_key = long_key + "k";
        n = n + 1;
    }
    let long_doc = long_key + ": 1\n";
    match yaml_parse(&long_doc) {
        Ok(v) => {
            let dumped = yaml_dump(&v);
            print("yaml_long_explicit=");
            println(dumped.slice(0, 2) == "? ");
            match yaml_parse(&dumped) {
                Ok(v2) => {
                    print("yaml_long_roundtrip=");
                    println(yaml_equals(&v, &v2));
                },
                Err(e) => println("yaml_long_roundtrip=ERR " + e)
            };
        },
        Err(e) => println("yaml_long=ERR " + e)
    };
    return 0;
}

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
    // arg2 model, arg3 spec, arg4 ext name (or "-"),
    // arg5 ext file path.
    let bytes = read_all(arg(2));
    let spec = read_all(arg(3));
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
    var model = ml_onnx_parse(&bytes);
    if arg(4) != "-" {
        let ext_names: List<String> = [arg(4)];
        let ext_contents: List<String> = [read_all(arg(5))];
        model = ml_onnx_parse_with_external(
            &bytes, &ext_names, &ext_contents);
    }
    print("parse ");
    print(model.ok);
    print(" ");
    println(model.error);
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
'''.replace("__MD__", md).replace("__TPL__", tpl)


def formats_checks(exe):
    out = run(exe)
    lines = {}
    current = None
    for line in out.splitlines():
        if "=" in line and line.split("=", 1)[0].replace(
                "_", "").isalnum() and not line.startswith(" "):
            current = line.split("=", 1)[0]
            lines[current] = line.split("=", 1)[1]
        elif current is not None:
            lines[current] += "\n" + line
    for idx, case in enumerate(MD_CASES):
        want = commonmark.commonmark(case).strip()
        got = lines.get(f"md{idx}", "").strip()
        check(got == want, f"markdown emphasis {case!r}",
              f"got {got!r} want {want!r}")
    env = Environment()
    for idx, case in enumerate(TPL_CASES):
        want = env.from_string(
            "{{s|upper}}|{{s|lower}}|{{s|title}}"
            "|{{s|capitalize}}").render(s=case)
        got = lines.get(f"tpl{idx}", "").lstrip("=").strip().replace("&lt;", "<").replace("&gt;", ">")
        check(got == want, f"template case {case[:24]!r}",
              f"got {got!r} want {want!r}")
    check(lines.get("yaml_complex", "").strip() ==
          "? [a, b]\n: 1\n? {x: 1}\n:\n  y: 2\nplain: 3",
          "yaml complex-key explicit dump",
          repr(lines.get("yaml_complex")))
    check(lines.get("yaml_complex_roundtrip") == "true",
          "yaml complex-key round-trip")
    check("? [k]" in lines.get("yaml_nested_complex", ""),
          "yaml nested complex-key explicit dump",
          repr(lines.get("yaml_nested_complex")))
    check(lines.get("yaml_nested_roundtrip") == "true",
          "yaml nested complex-key round-trip")
    check(lines.get("yaml_long_explicit") == "true",
          "yaml long key explicit dump")
    check(lines.get("yaml_long_roundtrip") == "true",
          "yaml long key round-trip")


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


def tensor_external(name, dims, location, offset, length):
    body = b"".join(field_var(1, d) for d in dims)
    body += field_var(2, 1)
    body += field_str(8, name)
    for key, value in (("location", location),
                       ("offset", str(offset)),
                       ("length", str(length))):
        entry = field_str(1, key) + field_str(2, value)
        body += field_len(13, entry)
    body += field_var(14, 1)  # data_location = EXTERNAL
    return body


def attr_int(name, v):
    return field_str(1, name) + field_var(3, v) + field_var(20, 2)


def attr_tensor(tensor):
    return (field_str(1, "value")
            + field_len(5, tensor) + field_var(20, 4))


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


def run_onnx(exe, tmp, name, model_bytes, shape, data,
             ext=None):
    model_path = tmp / f"{name}.onnx"
    model_path.write_bytes(model_bytes)
    spec = " ".join(
        [str(len(shape))] + [str(d) for d in shape]
        + [str(len(data))]
        + [str(round(v * 1e6)) for v in data])
    spec_path = tmp / f"{name}.spec"
    spec_path.write_text(spec)
    args = ["onnx", str(model_path), str(spec_path)]
    if ext is not None:
        ext_name, ext_bytes = ext
        ext_path = tmp / f"{name}.ext"
        ext_path.write_bytes(ext_bytes)
        args += [ext_name, str(ext_path)]
    else:
        args += ["-", "-"]
    out = run(exe, *args)
    parsed = {}
    for line in out.splitlines():
        parts = line.split()
        if parts:
            parsed[parts[0]] = parts[1:]
    return {
        "parse_ok": parsed["parse"][0] == "true",
        "parse_error": int(parsed["parse"][1]),
        "ok": parsed["onnx"][0] == "true",
        "error": int(parsed["onnx"][1]),
        "shape": [int(v) for v in parsed.get("shape", [])],
        "data": np.array(
            [int(v) / 1e6 for v in parsed.get("data", [])]),
    }


def expect_onnx(exe, tmp, name, model_bytes, shape, data,
                expected, label, ext=None, tol=2e-5):
    res = run_onnx(exe, tmp, name, model_bytes, shape,
                   data, ext=ext)
    expected = np.asarray(expected, dtype=float)
    good = (res["ok"]
            and res["shape"] == list(expected.shape)
            and res["data"].size == expected.size
            and np.allclose(res["data"], expected.ravel(),
                            atol=tol, rtol=1e-4))
    check(good, label,
          f"ok={res['ok']} err={res['error']} "
          f"shape={res['shape']} data={res['data']} "
          f"want {expected.shape} {expected.ravel()}")


def onnx_checks(exe, tmp):
    rng = np.random.default_rng(18)
    x = rng.normal(size=(2, 2))
    w = rng.normal(size=(2, 3))
    ext_bytes = b"PADPAD12" + struct.pack(
        "<6f", *w.ravel()) + b"tail"
    ext_model = model(
        [node("MatMul", ["X", "W"], ["Y"])],
        [tensor_external("W", [2, 3], "weights.bin", 8, 24)])
    res = run_onnx(exe, tmp, "ext_plain", ext_model,
                   [2, 2], x.ravel())
    check(not res["parse_ok"] and res["parse_error"] == 3,
          "onnx external without file fails closed",
          f"{res}")
    expect_onnx(exe, tmp, "ext", ext_model, [2, 2],
                x.ravel(), x @ w,
                "onnx external initializer offset/length",
                ext=("weights.bin", ext_bytes))
    res = run_onnx(exe, tmp, "ext_missing", ext_model,
                   [2, 2], x.ravel(),
                   ext=("other.bin", ext_bytes))
    check(not res["parse_ok"] and res["parse_error"] == 3,
          "onnx external wrong location fails closed",
          f"{res}")
    expect_onnx(
        exe, tmp, "ext_basename", ext_model, [2, 2],
        x.ravel(), x @ w,
        "onnx external basename match",
        ext=("subdir/weights.bin", ext_bytes))

    const_model = model(
        [node("Constant", [], ["C"],
              [attr_tensor(tensor_external(
                  "C", [2], "c.bin", 0, 8))]),
         node("Add", ["X", "C"], ["Y"])], [])
    expect_onnx(exe, tmp, "ext_const", const_model,
                [2], [1.0, 2.0], [11.0, 22.0],
                "onnx external Constant tensor",
                ext=("c.bin", struct.pack("<2f", 10, 20)))

    a = rng.normal(size=(2, 2))
    b = rng.normal(size=(2, 2))
    inits = [tensor_f32("A", [2, 2], a.ravel()),
             tensor_f32("B", [2, 2], b.ravel()),
             tensor_i64("POS", [], [-1]),
             tensor_i64("ZERO", [], [0]),
             tensor_i64("ONE", [], [1])]
    expect_onnx(
        exe, tmp, "seq_at", model(
            [node("SequenceConstruct", ["A", "B"], ["S"]),
             node("SequenceAt", ["S", "POS"], ["Y"])],
            inits),
        [1], [0.0], b, "onnx SequenceConstruct+At(-1)")
    expect_onnx(
        exe, tmp, "seq_len", model(
            [node("SequenceEmpty", [], ["S"]),
             node("SequenceInsert", ["S", "A"], ["S2"]),
             node("SequenceInsert",
                  ["S2", "B", "ZERO"], ["S3"]),
             node("SequenceLength", ["S3"], ["Y"])],
            inits),
        [1], [0.0], np.array(2.0),
        "onnx SequenceEmpty/Insert/Length")
    expect_onnx(
        exe, tmp, "seq_erase", model(
            [node("SequenceConstruct", ["A", "B"], ["S"]),
             node("SequenceErase", ["S", "ZERO"], ["S2"]),
             node("SequenceAt", ["S2", "ZERO"], ["Y"])],
            inits),
        [1], [0.0], b, "onnx SequenceErase")
    res = run_onnx(
        exe, tmp, "seq_oob", model(
            [node("SequenceConstruct", ["A"], ["S"]),
             node("SequenceAt", ["S", "ONE"], ["Y"])],
            inits),
        [1], [0.0])
    check(not res["ok"] and res["error"] == 4,
          "onnx SequenceAt out of range error 4", f"{res}")

    x23 = rng.normal(size=(2, 3))
    expect_onnx(
        exe, tmp, "split_seq", model(
            [node("SplitToSequence", ["X", "SPLIT"], ["S"],
                  [attr_int("axis", 1),
                   attr_int("keepdims", 1)]),
             node("ConcatFromSequence", ["S"], ["Y"],
                  [attr_int("axis", 1)])],
            [tensor_i64("SPLIT", [2], [1, 2])]),
        [2, 3], x23.ravel(), x23,
        "onnx SplitToSequence+ConcatFromSequence")
    expect_onnx(
        exe, tmp, "split_seq_nokeep", model(
            [node("SplitToSequence", ["X"], ["S"],
                  [attr_int("axis", 0),
                   attr_int("keepdims", 0)]),
             node("SequenceAt", ["S", "ONE"], ["Y"])],
            inits),
        [2, 3], x23.ravel(), x23[1],
        "onnx SplitToSequence keepdims=0")
    expect_onnx(
        exe, tmp, "concat_new_axis", model(
            [node("SequenceConstruct", ["A", "B"], ["S"]),
             node("ConcatFromSequence", ["S"], ["Y"],
                  [attr_int("axis", 1),
                   attr_int("new_axis", 1)])],
            inits),
        [1], [0.0], np.stack([a, b], axis=1),
        "onnx ConcatFromSequence new_axis")


def main():
    if not YEVC.exists():
        print(f"missing {YEVC}; cargo build --release first")
        return 1
    with tempfile.TemporaryDirectory(dir=tmp_parent()) as td:
        tmp = Path(td)
        source = (imp(tmp, "template.yev")
                  + imp(tmp, "yaml.yev")
                  + imp(tmp, "markdown.yev")
                  + imp(tmp, "ml.yev")
                  + formats_probe())
        exe = build(source, tmp, "closure18_stage123")
        formats_checks(exe)
        onnx_checks(exe, tmp)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
