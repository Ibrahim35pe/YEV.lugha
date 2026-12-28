# `std/url.yev`

YEV standard library: URL parsing, building, resolution and query
strings (written in YEV), following RFC 3986.

A Url keeps the components separate and remembers whether an
authority ("//..."), query ("?...") and fragment ("#...") were
present, so url_to_string(url_parse(s)) == s for every accepted s
except that a port's leading zeros are canonicalised
(":080" becomes ":80"); call url_normalize for full
normalisation.

Validation is stricter than Python's urllib.parse (which accepts
almost anything): the scheme must match RFC 3986, a port must be
digits in 0..65535, percent-escapes must be well-formed, spaces and
control characters are rejected everywhere, and an IPv6 host must
be bracketed. Relative references parse fine (scheme == "") so
url_resolve can consume them; url_is_absolute tells them apart.
Host names are not IDNA/punycode processed and are kept as written
(url_normalize lowercases them).

## Status

**(3) not yet complete in the documents' full sense** — component `url`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/url.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/url.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/url.yev (see docs/std/url.md).
// Build and run: yevc run examples/std/url.yev
// Expected stdout:
// url=https://example.com:8443/items?page=2
import "../../std/url.yev";

fn main() -> Int {
    match url_parse(&"https://example.com:8443/items?page=2") {
        Some(url) => println("url=" + url_to_string(&url)),
        None => println("invalid url"),
    };
    return 0;
}
```

Output:

```output
url=https://example.com:8443/items?page=2
```

## Types

- `struct Url`
- `struct UrlQueryPair`
- `struct UrlWhatwg`

## Constants

`URL_ENCODE_C0`, `URL_ENCODE_FRAGMENT`, `URL_ENCODE_QUERY`, `URL_ENCODE_SPECIAL_QUERY`, `URL_ENCODE_PATH`, `URL_ENCODE_USERINFO`, `URL_ENCODE_COMPONENT`, `URL_ENCODE_FORM`, `URL_ENCODE_OPAQUE_HOST`

## Functions

85 top-level functions. Methods on the types above are documented by their declarations in `std/url.yev` and by `yevc doc std/url.yev`.

```text
fn url_empty() -> Url
fn url_clone(u: &Url) -> Url
fn url_is_alpha(b: Int) -> Bool
fn url_is_digit(b: Int) -> Bool
fn url_is_unreserved(b: Int) -> Bool
fn url_hex_value(b: Int) -> Int
fn url_component_ok(s: &String) -> Bool
fn url_is_sub_delim(b: Int) -> Bool
fn url_component_chars_ok(s: &String, kind: Int) -> Bool
fn url_path_ok(s: &String) -> Bool
fn url_query_ok(s: &String) -> Bool
fn url_userinfo_ok(s: &String) -> Bool
fn url_host_ok(s: &String) -> Bool
fn url_index_of(s: &String, b: Int, from: Int) -> Int
fn url_last_index_of(s: &String, b: Int) -> Int
fn url_lower(s: &String) -> String
fn url_parse(s: &String) -> Option<Url>
fn url_parse_port(s: &String) -> Int
fn url_ipv4_tail_ok(s: &String) -> Bool
fn url_ipv6_literal_ok(host: &String) -> Bool
fn url_is_absolute(u: &Url) -> Bool
fn url_to_string(u: &Url) -> String
fn url_default_port(scheme: &String) -> Int
fn url_effective_port(u: &Url) -> Int
fn url_origin(u: &Url) -> String
fn url_percent_encode(s: &String, safe: &String) -> String
fn url_percent_decode(s: &String) -> Option<String>
fn url_form_encode(s: &String) -> String
fn url_form_decode(s: &String) -> Option<String>
fn url_query_parse(query: &String) -> Option<List<UrlQueryPair>>
fn url_query_build(pairs: &List<UrlQueryPair>) -> String
fn url_query_get(pairs: &List<UrlQueryPair>, key: &String) -> Option<String>
fn url_query_get_all(pairs: &List<UrlQueryPair>, key: &String) -> List<String>
fn url_remove_dot_segments(path: &String) -> String
fn url_drop_last_segment(path: &String) -> String
fn url_path_segments(path: &String) -> List<String>
fn url_join_path(base_path: &String, ref_path: &String) -> String
fn url_resolve(base: &String, ref: &String) -> Option<Url>
fn url_resolve_string(base: &String, ref: &String) -> Option<String>
fn url_percent_normalize(s: &String) -> String
fn url_hex_group(value: Int) -> String
fn url_ipv6_canonical(host: &String) -> String
fn url_normalize(u: &Url) -> Url
fn url_normalize_string(s: &String) -> Option<String>
fn url_equivalent(a: &String, b: &String) -> Bool
fn url_username(u: &Url) -> Option<String>
fn url_password(u: &Url) -> Option<String>
fn url_query_set(u: &Url, key: &String, value: &String) -> Url
fn url_query_remove(u: &Url, key: &String) -> Url
fn url_utf8_codepoints(s: &String) -> Option<List<Int> >
fn url_codepoints_to_string(cps: &List<Int>) -> Option<String>
fn url_puny_adapt(delta_in: Int, num_points: Int, first: Bool) -> Int
fn url_puny_digit(d: Int) -> Int
fn url_puny_value(b: Int) -> Int
fn url_idna_fold_into(out: &mut List<Int>, cp: Int) -> Unit
fn url_punycode_encode(label: &String) -> Option<String>
fn url_punycode_decode(label: &String) -> Option<String>
fn url_host_to_ascii(host: &String) -> Option<String>
fn url_hostname_valid(host: &String) -> Bool
fn url_is_special_scheme(scheme: &String) -> Bool
fn url_whatwg_default_port(scheme: &String) -> Int
fn url_percent_encode_non_ascii(s: &String) -> String
fn url_whatwg_normalize(s: &String) -> Option<String>
fn url_ipv4_number(part: &String) -> Option<Int>
fn url_host_ends_in_number(host: &String) -> Bool
fn url_ipv4_parse_whatwg(host: &String) -> Option<String>
fn url_host_canonicalize_whatwg(host: &String) -> Option<String>
fn url_whatwg_encode_byte(b: Int, set_kind: Int) -> Bool
fn url_whatwg_percent_encode(s: &String, set_kind: Int) -> String
fn url_whatwg_is_drive_letter(s: &String) -> Bool
fn url_whatwg_dot_kind(segment: &String) -> Int
fn url_whatwg_normalize_path(path: &String) -> String
fn url_whatwg_forbidden_host_byte(b: Int) -> Bool
fn url_whatwg_decode_host(host: &String) -> Option<String>
fn url_whatwg_parse(s: &String) -> Option<UrlWhatwg>
fn url_whatwg_to_string(u: &UrlWhatwg) -> String
fn url_whatwg_parse_string(s: &String) -> Option<String>
fn url_ipv6_group_values(inner: &String) -> Option<List<Int> >
fn url_whatwg_ipv6_canonical(host: &String) -> Option<String>
fn url_whatwg_clean_ref(s: &String) -> String
fn url_whatwg_ref_scheme(text: &String) -> String
fn url_whatwg_clone(u: &UrlWhatwg) -> UrlWhatwg
fn url_whatwg_resolve_relative(base: &UrlWhatwg, text: &String) -> Option<UrlWhatwg>
fn url_whatwg_resolve(base: &String, ref: &String) -> Option<UrlWhatwg>
fn url_whatwg_resolve_string(base: &String, ref: &String) -> Option<String>
```
