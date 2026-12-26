#!/usr/bin/env python3
"""Closure pass check: yev.data / yev.json (spec chapter 20.8).

Probes the catalog surface (parseJson, stringifyJson, encode<T>,
decode<T>, validate<T>, parseCsv, writeCsv, parseXml,
serialize<T>/deserialize<T>) plus schema validation/export and
typed CSV records, comparing against Python json/csv/xml
references (REF lines) and asserting the rejection policy:
non-conforming data is an Err, never silently dropped --
duplicate keys, extra fields, missing fields, wrong types,
invalid UTF-8, NUL bytes, NaN/Infinity, unknown envelope/schema
fields, ragged typed CSV, and size/depth limit breaches.
Ends with an outside-developer trial program.
"""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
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


def yev_str(s):
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\u{%x}" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


JSON_DOCS = [
    '{"name":"ibrahim","age":30,"admin":true,"nick":null}',
    '[1,2.5,"three",[true],{"a":1}]',
    '9007199254740993',
    '123456789012345678901234567890',
    '-9223372036854775808',
    '{"big":18446744073709551615,"small":-0}',
    '"سلام \\u00e9 \\ud83d\\ude00"',
    '{"esc":"a\\nb\\t\\"q\\" \\\\ \\/ \\b\\f\\r"}',
    '3.141592653589793',
    '1.5e300',
    '5e-324',
    '{"nested":{"list":[[[{"deep":1}]]]},"empty":{},"arr":[]}',
    'true',
    'null',
    '"plain"',
]
JSON_BAD = [
    '{"a":1,"a":2}',          # duplicate key: first value dropped
    '{"a":1} garbage',
    '"\\ud800"',              # lone high surrogate
    '"\\udc00"',              # lone low surrogate
    'NaN',
    'Infinity',
    '01',
    "{'a':1}",
    '{a:1}',
    '[1,]',
    '{"a":}',
    '1e999',                  # overflows Float
    '"unterminated',
    '',
    '\ufeff{"a":1}',          # BOM is not JSON whitespace
]
CSV_DOCS = [
    "a,b,c\n1,2,3\n",
    'a,"b,c","d""e"\n"x\ny",,z',
    "single",
    "a,,c\n,,\n",
    '"quoted"',
    "name,note\nقهوة,\"hot, fresh\"\n",
    "a,b\r\n1,2\r\n",
]
CSV_ROWS = [
    [["a", "b"], ["1", "2"]],
    [["x,y", 'q"q'], ["line\nbreak", ""]],
    [["only"]],
    [["", ""], ["", "end"]],
]
XML_DOCS = [
    '<catalog><book id="1"><title>A &amp; B</title></book></catalog>',
    '<r a="1" b="&quot;x&quot;">text<child/>tail</r>',
    '<?xml version="1.0" encoding="UTF-8"?><r>سلام</r>',
    '<r><![CDATA[a < b]]><!-- note --><?pi data?></r>',
]
XML_BAD = [
    '<r a="1" a="2"/>',                       # duplicate attribute
    '<r></q>',                                # mismatched tags
    '<!DOCTYPE r [<!ENTITY x "boom">]><r>&x;</r>',  # DTD entities
    '<?xml version="1.0" encoding="ISO-8859-1"?><r>x</r>',
    '<r></r>',                          # control character
    '<r>&undefined;</r>',
    '<r/><extra/>',                           # two roots
    'not xml',
]


def build_program():
    p = []
    p.append(f'import "{ROOT}/std/data.yev";')
    p.append("""
@derive(Serialize, Deserialize)
struct Address { city: String, zip: Int }
@derive(Serialize, Deserialize)
enum Status { Active, Suspended(String), Level(Int, Bool) }
@derive(Serialize, Deserialize)
struct User {
    name: String, age: Int, score: Float, admin: Bool,
    tags: List<String>, nick: Option<String>,
    address: Address, status: Status,
    pair: (Int, String), big: UInt64, small: Int8,
    initial: Char
}
fn make_user() -> User {
    return User {
        name: "ibrahim", age: 30, score: 9.5, admin: true,
        tags: ["a", "b"], nick: Option::None,
        address: Address { city: "Cairo", zip: 11511 },
        status: Status::Suspended("late"), pair: (7, "x"),
        big: 18446744073709551615u64, small: 3i8, initial: 'i'
    };
}
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn ref_escaped(name: &String, value: &String) -> Unit {
    var out = "";
    var i = 0;
    while i < value.len() {
        let b = value.byte_at(i);
        if b == 92 { out = out + "\\\\\\\\"; }
        else if b == 10 { out = out + "\\\\n"; }
        else if b == 13 { out = out + "\\\\r"; }
        else if b == 9 { out = out + "\\\\t"; }
        else { out = out + value.slice(i, i + 1); }
        i = i + 1;
    }
    println("REF " + name + "=" + out);
}
fn ref_bool(name: &String, value: Bool) -> Unit {
    println("REF " + name + "=" + (if value { "1" } else { "0" }));
}
fn bytes_str(bs: List<Int>) -> String {
    var pieces: List<String> = [];
    var i = 0;
    while i < bs.len() { pieces.push(byte_string(bs[i])); i = i + 1; }
    return json_join_pieces(pieces);
}
fn main() -> Int {
""")
    # JSON valid: canonical stringify
    for i, doc in enumerate(JSON_DOCS):
        p.append(f"""
    match parseJson(&{yev_str(doc)}) {{
        Ok(v) => ref_escaped(&"json_{i}",
            &match json_canonical_checked(&v) {{
                Ok(t) => t, Err(e) => "ERR"
            }}),
        Err(e) => ref(&"json_{i}", &"ERR")
    }};""")
    for i, doc in enumerate(JSON_BAD):
        p.append(f"""
    ref(&"jsonbad_{i}", &match parseJson(&{yev_str(doc)}) {{
        Ok(v) => "OK", Err(e) => "ERR"
    }});""")
    # CSV valid parse (flatten) + format
    for i, doc in enumerate(CSV_DOCS):
        p.append(f"""
    match parseCsv(&{yev_str(doc)}) {{
        Ok(rows) => {{
            var flat = "";
            var ri = 0;
            while ri < rows.len() {{
                if ri > 0 {{ flat = flat + "\\u{{1e}}"; }}
                var fi = 0;
                while fi < rows[ri].len() {{
                    if fi > 0 {{ flat = flat + "\\u{{1f}}"; }}
                    flat = flat + rows[ri][fi];
                    fi = fi + 1;
                }}
                ri = ri + 1;
            }}
            ref_escaped(&"csv_{i}", &flat);
            ref_escaped(&"csvfmt_{i}",
                &match writeCsv(&rows) {{
                    Ok(v) => v, Err(e) => "ERR"
                }});
        }},
        Err(e) => ref(&"csv_{i}", &"ERR")
    }};""")
    for i, rows in enumerate(CSV_ROWS):
        lit = "[" + ", ".join(
            "[" + ", ".join(yev_str(c) for c in row) + "]"
            for row in rows) + "]"
        p.append(f"""
    ref_escaped(&"csvwrite_{i}",
        &match writeCsv(&{lit}) {{ Ok(v) => v, Err(e) => "ERR" }});""")
    # XML valid: serialize back
    for i, doc in enumerate(XML_DOCS):
        p.append(f"""
    match parseXml(&{yev_str(doc)}) {{
        Ok(v) => ref_escaped(&"xml_{i}", &xml_serialize(&v)),
        Err(e) => ref(&"xml_{i}", &"ERR")
    }};""")
    for i, doc in enumerate(XML_BAD):
        p.append(f"""
    ref(&"xmlbad_{i}", &match parseXml(&{yev_str(doc)}) {{
        Ok(v) => "OK", Err(e) => "ERR"
    }});""")
    p.append(r"""
    // Invalid UTF-8 / NUL rejection in all three parsers.
    ref(&"json_badutf8", &match parseJson(&bytes_str([34, 97, 255, 34])) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"json_overlong", &match parseJson(&bytes_str([34, 192, 175, 34])) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"csv_badutf8", &match parseCsv(&bytes_str([97, 44, 255, 10])) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"csv_nul", &match parseCsv(&"a\u{0}b,c\n") {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"csv_write_nul", &match writeCsv(&[["a\u{0}b"]]) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"xml_badutf8", &match parseXml(&bytes_str([60, 114, 62, 255, 60, 47, 114, 62])) {
        Ok(v) => "OK", Err(e) => "ERR" });
    // Checked stringify rejects NaN/Infinity/bad UTF-8/dup keys.
    ref(&"stringify_nan", &match stringifyJson(&json_number(0.0 / 0.0)) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"stringify_inf", &match stringifyJson(&json_number(1.0 / 0.0)) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"stringify_badutf8", &match stringifyJson(
            &json_string(&bytes_str([97, 255]))) {
        Ok(v) => "OK", Err(e) => "ERR" });
    var dup = Json { kind: JSON_OBJECT, b: false, n: 0.0, s: "",
        items: [json_int(1), json_int(2)], keys: ["a", "a"],
        exact: "" };
    ref(&"stringify_dup", &match stringifyJson(&dup) {
        Ok(v) => "OK", Err(e) => "ERR" });
    // Exact integers.
    ref_bool(&"bigint_as_int_none", match parseJson(&"9007199254740993") {
        Ok(v) => match json_as_int(&v) {
            Some(n) => n == 9007199254740993, None => false },
        Err(e) => false });
    ref_bool(&"bigint_beyond_int", match parseJson(&"99999999999999999999999") {
        Ok(v) => match json_as_int(&v) {
            Some(n) => false, None => true },
        Err(e) => false });
    // Limits: size and depth are Err, never truncation.
    ref(&"json_size_limit", &match json_parse_limited(&"[1,2,3]", 4, 200) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"json_depth_limit", &match json_parse_limited(&"[[[[1]]]]", 0 - 1, 2) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"csv_size_limit", &match csv_parse_limited(&"a,b\n1,2\n", 3) {
        Ok(v) => "OK", Err(e) => "ERR" });
    ref(&"xml_depth_limit", &match xml_parse_limited(&"<a><b><c/></b></a>", 0 - 1, 2) {
        Ok(v) => "OK", Err(e) => "ERR" });
    var deep = "";
    var di = 0;
    while di < 250 { deep = deep + "["; di = di + 1; }
    ref(&"parsejson_depth_cap", &match parseJson(&deep) {
        Ok(v) => "OK", Err(e) => "ERR" });

    // ---- Schema validation: extra-field policy ----
    var user_schema = data_schema_object(&"User", 1);
    user_schema = data_schema_field(&user_schema, &"name",
        data_schema_length(&data_schema_string(), 1, 50), true);
    user_schema = data_schema_field(&user_schema, &"age",
        data_schema_range(&data_schema_int(), 0.0, 150.0), true);
    user_schema = data_schema_field(&user_schema, &"role",
        data_schema_allowed(&data_schema_string(),
            &["admin", "member"]), false);
    match parseJson(&"{\"name\":\"ib\",\"age\":30}") {
        Ok(v) => ref_bool(&"schema_ok",
            match data_validate(&v, &user_schema) {
                Ok(x) => true, Err(e) => false }),
        Err(e) => ref_bool(&"schema_ok", false)
    };
    match parseJson(&"{\"name\":\"ib\",\"age\":30,\"extra\":1}") {
        Ok(v) => ref_bool(&"schema_extra_rejected",
            match data_validate(&v, &user_schema) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"schema_extra_rejected", false)
    };
    match parseJson(&"{\"name\":\"ib\",\"age\":30,\"extra\":1}") {
        Ok(v) => ref_bool(&"schema_extra_allowed",
            match data_validate(&v,
                    &data_schema_extra_allow(&user_schema)) {
                Ok(x) => true, Err(e) => false }),
        Err(e) => ref_bool(&"schema_extra_allowed", false)
    };
    match parseJson(&"{\"age\":30}") {
        Ok(v) => ref_bool(&"schema_missing_rejected",
            match data_validate(&v, &user_schema) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"schema_missing_rejected", false)
    };
    match parseJson(&"{\"name\":\"ib\",\"age\":999}") {
        Ok(v) => ref_bool(&"schema_range_rejected",
            match data_validate(&v, &user_schema) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"schema_range_rejected", false)
    };
    match parseJson(&"{\"name\":\"ib\",\"age\":30,\"role\":\"root\"}") {
        Ok(v) => ref_bool(&"schema_allowed_rejected",
            match data_validate(&v, &user_schema) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"schema_allowed_rejected", false)
    };
    match parseJson(&"{\"name\":5,\"age\":\"x\"}") {
        Ok(v) => ref(&"schema_error_count",
            &json_int_to_string(
                data_validate_all(&v, &user_schema).len())),
        Err(e) => ref(&"schema_error_count", &"ERR")
    };
    // Schema export/import round-trip + strictness.
    let exported = data_schema_to_json(&user_schema);
    ref_escaped(&"schema_export",
        &match json_canonical_checked(&exported) {
            Ok(t) => t, Err(e) => "ERR" });
    match data_schema_from_json(&exported) {
        Ok(back) => ref_bool(&"schema_roundtrip",
            match json_canonical_checked(
                    &data_schema_to_json(&back)) {
                Ok(t) => match json_canonical_checked(&exported) {
                    Ok(u) => t == u, Err(e) => false },
                Err(e) => false }),
        Err(e) => ref_bool(&"schema_roundtrip", false)
    };
    match parseJson(&"{\"$yev_schema\":1,\"kind\":\"int\",\"bogus\":1}") {
        Ok(v) => ref_bool(&"schema_import_strict",
            match data_schema_from_json(&v) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"schema_import_strict", false)
    };
    match parseJson(&"{\"$yev_schema\":99,\"kind\":\"int\"}") {
        Ok(v) => ref_bool(&"schema_import_version",
            match data_schema_from_json(&v) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"schema_import_version", false)
    };

    // ---- Typed CSV records ----
    var csv_schema = data_schema_object(&"Person", 1);
    csv_schema = data_schema_field(&csv_schema, &"name",
        data_schema_string(), true);
    csv_schema = data_schema_field(&csv_schema, &"age",
        data_schema_int(), true);
    csv_schema = data_schema_field(&csv_schema, &"score",
        data_schema_option(data_schema_float()), false);
    match parseCsv(&"name,age,score\nib,30,9.5\nana,25,\n") {
        Ok(rows) => match data_validate_csv(&rows, &csv_schema) {
            Ok(records) => {
                var arr = json_array();
                var ri = 0;
                while ri < records.len() {
                    json_array_push(&mut arr,
                        json_clone(&records[ri]));
                    ri = ri + 1;
                }
                ref_escaped(&"csv_records",
                    &match json_canonical_checked(&arr) {
                        Ok(t) => t, Err(e) => "ERR" });
                ref_escaped(&"csv_records_write",
                    &match data_write_csv_records(&records,
                            &csv_schema) {
                        Ok(t) => t, Err(e) => "ERR" });
            },
            Err(e) => ref(&"csv_records", &"ERR")
        },
        Err(e) => ref(&"csv_records", &"ERR")
    };
    match parseCsv(&"name,age,score\nib,30\n") {
        Ok(rows) => ref_bool(&"csv_ragged_rejected",
            match data_validate_csv(&rows, &csv_schema) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"csv_ragged_rejected", false)
    };
    match parseCsv(&"name,age,extra\nib,30,1\n") {
        Ok(rows) => ref_bool(&"csv_header_rejected",
            match data_validate_csv(&rows, &csv_schema) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"csv_header_rejected", false)
    };
    match parseCsv(&"name,age,score\nib,thirty,9.5\n") {
        Ok(rows) => ref_bool(&"csv_cell_type_rejected",
            match data_validate_csv(&rows, &csv_schema) {
                Ok(x) => false, Err(e) => true }),
        Err(e) => ref_bool(&"csv_cell_type_rejected", false)
    };

    // ---- Derived codec ----
    match serialize(make_user(), &"json") {
        Ok(t) => ref_escaped(&"derive_json", &t),
        Err(e) => ref(&"derive_json", &"ERR")
    };
    match serialize(make_user(), &"xml") {
        Ok(t) => {
            ref_escaped(&"derive_xml", &t);
            match deserialize::<User>(&t, &"xml") {
                Ok(back) => ref_bool(&"derive_xml_roundtrip",
                    back.name == "ibrahim" && back.age == 30
                        && back.big == 18446744073709551615u64),
                Err(e) => ref_bool(&"derive_xml_roundtrip", false)
            };
        },
        Err(e) => ref(&"derive_xml", &"ERR")
    };
    match encode(make_user()) {
        Ok(bytes) => {
            match data_bytes_to_string(&bytes) {
                Ok(t) => ref_escaped(&"derive_envelope", &t),
                Err(e) => ref(&"derive_envelope", &"ERR")
            };
            match decode::<User>(&bytes) {
                Ok(back) => ref_bool(&"derive_envelope_roundtrip",
                    back.name == "ibrahim"
                        && back.address.city == "Cairo"),
                Err(e) => ref_bool(
                    &"derive_envelope_roundtrip", false)
            };
        },
        Err(e) => ref(&"derive_envelope", &"ERR")
    };
    // Envelope tampering: type, version, extra field.
    match encode(make_user()) {
        Ok(bytes) => {
            match data_bytes_to_string(&bytes) {
                Ok(t) => {
                    match parseJson(&t) {
                        Ok(env) => {
                            var wrong_type = json_clone(&env);
                            json_object_put(&mut wrong_type,
                                &"type", json_string(&"Admin"));
                            match json_stringify_checked(
                                    &wrong_type) {
                                Ok(text) => ref_bool(
                                    &"envelope_type_rejected",
                                    match decode::<User>(
                                        &data_string_to_bytes(
                                            &text)) {
                                        Ok(x) => false,
                                        Err(e) => true }),
                                Err(e) => ref_bool(
                                    &"envelope_type_rejected",
                                    false)
                            };
                            var wrong_ver = json_clone(&env);
                            json_object_put(&mut wrong_ver,
                                &"version", json_int(99));
                            match json_stringify_checked(
                                    &wrong_ver) {
                                Ok(text) => ref_bool(
                                    &"envelope_version_rejected",
                                    match decode::<User>(
                                        &data_string_to_bytes(
                                            &text)) {
                                        Ok(x) => false,
                                        Err(e) => true }),
                                Err(e) => ref_bool(
                                    &"envelope_version_rejected",
                                    false)
                            };
                            var extra_env = json_clone(&env);
                            json_object_put(&mut extra_env,
                                &"admin", json_bool(true));
                            match json_stringify_checked(
                                    &extra_env) {
                                Ok(text) => ref_bool(
                                    &"envelope_extra_rejected",
                                    match decode::<User>(
                                        &data_string_to_bytes(
                                            &text)) {
                                        Ok(x) => false,
                                        Err(e) => true }),
                                Err(e) => ref_bool(
                                    &"envelope_extra_rejected",
                                    false)
                            };
                        },
                        Err(e) => ref_bool(
                            &"envelope_type_rejected", false)
                    };
                },
                Err(e) => ref_bool(&"envelope_type_rejected", false)
            };
        },
        Err(e) => ref_bool(&"envelope_type_rejected", false)
    };
    // Strict typed decoding.
    let good = "{\"name\":\"x\",\"age\":1,\"score\":1.5,"
        + "\"admin\":false,\"tags\":[],"
        + "\"address\":{\"city\":\"c\",\"zip\":1},"
        + "\"status\":\"Active\",\"pair\":[1,\"y\"],"
        + "\"big\":5,\"small\":2,\"initial\":\"x\"}";
    ref_bool(&"derive_option_absent_ok",
        match deserialize::<User>(&good, &"json") {
            Ok(v) => true, Err(e) => false });
    ref_bool(&"derive_extra_rejected",
        match deserialize::<User>(
            &"{\"name\":\"x\",\"age\":1,\"score\":1.5,\"admin\":false,\"tags\":[],\"address\":{\"city\":\"c\",\"zip\":1},\"status\":\"Active\",\"pair\":[1,\"y\"],\"big\":5,\"small\":2,\"initial\":\"x\",\"extra\":1}",
            &"json") {
            Ok(v) => false, Err(e) => true });
    ref_bool(&"derive_missing_rejected",
        match deserialize::<User>(
            &"{\"age\":1,\"score\":1.5,\"admin\":false,\"tags\":[],\"address\":{\"city\":\"c\",\"zip\":1},\"status\":\"Active\",\"pair\":[1,\"y\"],\"big\":5,\"small\":2,\"initial\":\"x\"}",
            &"json") {
            Ok(v) => false, Err(e) => true });
    ref_bool(&"derive_wrongtype_rejected",
        match deserialize::<User>(
            &"{\"name\":\"x\",\"age\":\"old\",\"score\":1.5,\"admin\":false,\"tags\":[],\"address\":{\"city\":\"c\",\"zip\":1},\"status\":\"Active\",\"pair\":[1,\"y\"],\"big\":5,\"small\":2,\"initial\":\"x\"}",
            &"json") {
            Ok(v) => false, Err(e) => true });
    ref_bool(&"derive_width_rejected",
        match deserialize::<User>(
            &"{\"name\":\"x\",\"age\":1,\"score\":1.5,\"admin\":false,\"tags\":[],\"address\":{\"city\":\"c\",\"zip\":1},\"status\":\"Active\",\"pair\":[1,\"y\"],\"big\":5,\"small\":200,\"initial\":\"x\"}",
            &"json") {
            Ok(v) => false, Err(e) => true });
    ref_bool(&"derive_unknown_variant_rejected",
        match deserialize::<Status>(&"\"Banned\"", &"json") {
            Ok(v) => false, Err(e) => true });
    ref_bool(&"derive_variant_extra_rejected",
        match deserialize::<Status>(
            &"{\"Suspended\":\"x\",\"Level\":[1,true]}", &"json") {
            Ok(v) => false, Err(e) => true });
    match serialize(Status::Level(3, true), &"json") {
        Ok(t) => ref_escaped(&"derive_enum_multi", &t),
        Err(e) => ref(&"derive_enum_multi", &"ERR")
    };
    ref_bool(&"validate_catalog_ok",
        match validate(make_user(),
                &User::data_encode_schema()) {
            Ok(x) => true, Err(e) => false });
    ref_bool(&"serialize_unknown_format",
        match serialize(make_user(), &"yaml") {
            Ok(t) => false, Err(e) => true });
    // CSV format through serialize: Json rows value.
    match parseJson(&"[[\"a\",\"b\"],[\"1\",\"2\"]]") {
        Ok(v) => match serialize(v, &"csv") {
            Ok(t) => ref_escaped(&"serialize_csv", &t),
            Err(e) => ref(&"serialize_csv", &"ERR")
        },
        Err(e) => ref(&"serialize_csv", &"ERR")
    };
    match parseJson(&"[[\"a\",null]]") {
        Ok(v) => ref_bool(&"serialize_csv_null_rejected",
            match serialize(v, &"csv") {
                Ok(t) => false, Err(e) => true }),
        Err(e) => ref_bool(&"serialize_csv_null_rejected", false)
    };
    match deserialize::<Json>(&"a,b\n1,2\n", &"csv") {
        Ok(v) => ref_escaped(&"deserialize_csv",
            &match json_canonical_checked(&v) {
                Ok(t) => t, Err(e) => "ERR" }),
        Err(e) => ref(&"deserialize_csv", &"ERR")
    };
    println("CLOSURE DATA TEST PASSED");
    return 0;
}
""")
    return "\n".join(p)


def unescape(s):
    out = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            out.append({"n": "\n", "r": "\r", "t": "\t",
                        "\\": "\\"}.get(nxt, nxt))
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def xml_canon(elem):
    return (elem.tag, dict(elem.attrib), (elem.text or ""),
            [(xml_canon(ch), ch.tail or "") for ch in elem])


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    src = build_program()
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src_path = Path(td) / "probe.yev"
        exe = Path(td) / "probe"
        src_path.write_text(src, encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)],
            cwd=ROOT)
        out = run([str(exe)], cwd=ROOT)
    assert "CLOSURE DATA TEST PASSED" in out, out[-3000:]
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value

    # JSON canonical vs Python (exact ints preserved by both).
    for i, doc in enumerate(JSON_DOCS):
        want = json.dumps(json.loads(doc), ensure_ascii=False,
                          sort_keys=True, separators=(",", ":"))
        # YEV renders -0 as 0 and integral floats without ".0";
        # the chosen docs only exercise -0.
        want = want.replace(":-0}", ":0}").replace(":-0,", ":0,")
        got = unescape(refs[f"json_{i}"])
        if isinstance(json.loads(doc), float):
            # Exponent spelling differs (1.5e300 vs Python
            # 1.5e+300); the value must be bit-identical.
            exact(f"json canonical {i}", float(got), float(want))
        else:
            exact(f"json canonical {i}", got, want)
    for i, doc in enumerate(JSON_BAD):
        exact(f"json bad {i} {doc!r}", refs[f"jsonbad_{i}"], "ERR")
    # CSV parse/format vs Python csv.
    for i, doc in enumerate(CSV_DOCS):
        rows = list(csv.reader(io.StringIO(doc, newline="")))
        flat = "\x1e".join("\x1f".join(r) for r in rows)
        exact(f"csv parse {i}", unescape(refs[f"csv_{i}"]), flat)
        buf = io.StringIO(newline="")
        csv.writer(buf, lineterminator="\n").writerows(rows)
        exact(f"csv format {i}", unescape(refs[f"csvfmt_{i}"]),
              buf.getvalue())
    for i, rows in enumerate(CSV_ROWS):
        buf = io.StringIO(newline="")
        csv.writer(buf, lineterminator="\n").writerows(rows)
        exact(f"csv write {i}", unescape(refs[f"csvwrite_{i}"]),
              buf.getvalue())
    # XML round-trip vs ElementTree canonical form.
    for i, doc in enumerate(XML_DOCS):
        got = ET.fromstring(unescape(refs[f"xml_{i}"]))
        want = ET.fromstring(doc)
        exact(f"xml roundtrip {i}", xml_canon(got), xml_canon(want))
    for i, doc in enumerate(XML_BAD):
        exact(f"xml bad {i}", refs[f"xmlbad_{i}"], "ERR")

    for name in [
            "json_badutf8", "json_overlong", "csv_badutf8", "csv_nul",
            "csv_write_nul", "xml_badutf8", "stringify_nan",
            "stringify_inf", "stringify_badutf8", "stringify_dup",
            "json_size_limit", "json_depth_limit", "csv_size_limit",
            "xml_depth_limit", "parsejson_depth_cap"]:
        exact(name, refs[name], "ERR")
    for name in [
            "bigint_as_int_none", "bigint_beyond_int", "schema_ok",
            "schema_extra_rejected", "schema_extra_allowed",
            "schema_missing_rejected", "schema_range_rejected",
            "schema_allowed_rejected", "schema_roundtrip",
            "schema_import_strict", "schema_import_version",
            "csv_ragged_rejected", "csv_header_rejected",
            "csv_cell_type_rejected", "derive_xml_roundtrip",
            "derive_envelope_roundtrip", "envelope_type_rejected",
            "envelope_version_rejected", "envelope_extra_rejected",
            "derive_option_absent_ok", "derive_extra_rejected",
            "derive_missing_rejected", "derive_wrongtype_rejected",
            "derive_width_rejected",
            "derive_unknown_variant_rejected",
            "derive_variant_extra_rejected", "validate_catalog_ok",
            "serialize_unknown_format",
            "serialize_csv_null_rejected"]:
        exact(name, refs[name], "1")
    exact("schema_error_count", refs["schema_error_count"], "2")
    # Schema export shape.
    exported = json.loads(unescape(refs["schema_export"]))
    exact("schema export kind", exported["kind"], "object")
    exact("schema export name", exported["name"], "User")
    exact("schema export extra policy", exported["extra"], "reject")
    exact("schema export fields",
          [f["name"] for f in exported["fields"]],
          ["name", "age", "role"])
    # Typed CSV records vs Python typed expectation.
    exact("csv records", json.loads(unescape(refs["csv_records"])),
          [{"name": "ib", "age": 30, "score": 9.5},
           {"name": "ana", "age": 25, "score": None}])
    exact("csv records write",
          unescape(refs["csv_records_write"]),
          "name,age,score\nib,30,9.5\nana,25,\n")
    # Derived JSON vs Python expectation (exact UInt64 max).
    derive_json = json.loads(unescape(refs["derive_json"]))
    exact("derive json", derive_json, {
        "name": "ibrahim", "age": 30, "score": 9.5, "admin": True,
        "tags": ["a", "b"], "nick": None,
        "address": {"city": "Cairo", "zip": 11511},
        "status": {"Suspended": "late"}, "pair": [7, "x"],
        "big": 18446744073709551615, "small": 3, "initial": "i"})
    envelope = json.loads(unescape(refs["derive_envelope"]))
    exact("envelope keys", sorted(envelope.keys()),
          ["$yev", "type", "value", "version"])
    exact("envelope type", envelope["type"], "User")
    exact("envelope version", envelope["version"], 1)
    # Derived XML parses with ElementTree and carries the values.
    root = ET.fromstring(unescape(refs["derive_xml"]))
    exact("derive xml root", (root.tag, root.attrib),
          ("value", {"type": "object"}))
    exact("derive enum multi",
          json.loads(unescape(refs["derive_enum_multi"])),
          {"Level": [3, True]})
    exact("serialize csv", unescape(refs["serialize_csv"]),
          "a,b\n1,2\n")
    exact("deserialize csv",
          json.loads(unescape(refs["deserialize_csv"])),
          [["a", "b"], ["1", "2"]])

    # ---- Outside-developer trial ----
    trial = f'''
import "{ROOT}/std/data.yev";
@derive(Serialize, Deserialize)
struct Order {{
    id: Int, customer: String, items: List<String>,
    total: Float, paid: Bool, note: Option<String>
}}
fn main() -> Int {{
    let order = Order {{
        id: 9007199254740993, customer: "سارة",
        items: ["قهوة", "شاي"], total: 19.75, paid: true,
        note: Option::Some("بدون سكر")
    }};
    match encode(order) {{
        Ok(bytes) => match decode::<Order>(&bytes) {{
            Ok(back) => println("order " + to_string(back.id)
                + " " + back.customer + " "
                + to_string(back.items.len())),
            Err(e) => println("decode failed: " + e)
        }},
        Err(e) => println("encode failed: " + e)
    }};
    var schema = data_schema_object(&"Sale", 1);
    schema = data_schema_field(&schema, &"item",
        data_schema_string(), true);
    schema = data_schema_field(&schema, &"qty",
        data_schema_int(), true);
    match parseCsv(&"item,qty\\nقهوة,2\\nشاي,1\\n") {{
        Ok(rows) => match data_validate_csv(&rows, &schema) {{
            Ok(records) => println("sales "
                + to_string(records.len())),
            Err(e) => println("csv failed: " + e)
        }},
        Err(e) => println("parse failed: " + e)
    }};
    match parseCsv(&"item,qty\\nقهوة,2,extra\\n") {{
        Ok(rows) => match data_validate_csv(&rows, &schema) {{
            Ok(records) => println("ragged accepted BAD"),
            Err(e) => println("ragged rejected")
        }},
        Err(e) => println("parse failed: " + e)
    }};
    return 0;
}}
'''
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src_path = Path(td) / "trial.yev"
        exe = Path(td) / "trial"
        src_path.write_text(trial, encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)],
            cwd=ROOT)
        trial_out = run([str(exe)], cwd=ROOT)
    assert "order 9007199254740993 سارة 2" in trial_out, trial_out
    assert "sales 2" in trial_out, trial_out
    assert "ragged rejected" in trial_out, trial_out
    REF_COUNT[0] += 3

    print(f"check_closure_data PASSED "
          f"({REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
