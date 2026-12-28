# `std/validation.yev`

YEV validation engine (written in YEV): validated value types --
email, phone, URL, capability grant, non-empty text, bounded
integer and a resource that must be closed.

Honest scope: these are parse-and-check types, not proof that an
address exists, that a mailbox accepts mail, that a phone number
is assigned, or that a URL answers. ASCII only: internationalised
email / IDNA hostnames are rejected rather than half-handled.
Struct fields are visible in YEV, so a caller could build a
literal by hand; every getter therefore re-checks the invariant
and returns "" / -1 / false for a tampered value instead of
trusting the `valid` flag alone.

## Status

**(3) not yet complete in the documents' full sense** — component `validation`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/validation.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/validation.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/validation.yev (see docs/std/validation.md).
// Build and run: yevc run examples/std/validation.yev
// Expected stdout:
// email_error=none
// host_label=true
// lower=yev
import "../../std/validation.yev";

fn main() -> Int {
    println("email_error=" + valid_error_name(valid_email_error(&"ibrahim@example.com")));
    println("host_label=" + to_string(valid_host_label_ok(&"example")));
    println("lower=" + valid_lower(&"YEV"));
    return 0;
}
```

Output:

```output
email_error=none
host_label=true
lower=yev
```

## Types

- `struct ValidEmail`
- `struct ValidPhone`
- `struct ValidUrl`
- `struct ValidCapability`
- `struct ValidInt`
- `struct ValidText`
- `struct ValidCloseable`
- `struct ValidScopedResult`
- `struct ValidIpv4`
- `struct ValidSemver`
- `struct ValidColor`

## Constants

`VALID_ERR_NONE`, `VALID_ERR_EMPTY`, `VALID_ERR_TOO_LONG`, `VALID_ERR_BAD_CHAR`, `VALID_ERR_BAD_SHAPE`, `VALID_ERR_OUT_OF_RANGE`, `VALID_ERR_EXPIRED`, `VALID_ERR_CLOSED`

## Functions

87 top-level functions. Methods on the types above are documented by their declarations in `std/validation.yev` and by `yevc doc std/validation.yev`.

```text
fn valid_error_name(code: Int) -> String
fn valid_copy(s: &String) -> String
fn valid_is_digit(b: Int) -> Bool
fn valid_is_alpha(b: Int) -> Bool
fn valid_is_alnum(b: Int) -> Bool
fn valid_lower_byte(b: Int) -> Int
fn valid_lower(s: &String) -> String
fn valid_is_blank(s: &String) -> Bool
fn valid_codepoint_len(s: &String) -> Int
fn valid_host_label_ok(label: &String) -> Bool
fn valid_split_byte(s: &String, sep: Int) -> List<String>
fn valid_index_of_byte(s: &String, byte: Int) -> Int
fn valid_email_error(s: &String) -> Int
fn valid_email_parse(s: &String) -> ValidEmail
fn valid_email_is_valid(email: &ValidEmail) -> Bool
fn valid_email_value(email: &ValidEmail) -> String
fn valid_email_local(email: &ValidEmail) -> String
fn valid_email_domain(email: &ValidEmail) -> String
fn valid_phone_error(s: &String) -> Int
fn valid_phone_parse(s: &String) -> ValidPhone
fn valid_phone_is_valid(phone: &ValidPhone) -> Bool
fn valid_phone_value(phone: &ValidPhone) -> String
fn valid_phone_has_plus(phone: &ValidPhone) -> Bool
fn valid_phone_digit_count(phone: &ValidPhone) -> Int
fn valid_url_invalid(error: Int) -> ValidUrl
fn valid_ipv4_ok(host: &String) -> Bool
fn valid_host_ok(host: &String) -> Bool
fn valid_url_parse(s: &String) -> ValidUrl
fn valid_url_is_valid(url: &ValidUrl) -> Bool
fn valid_url_value(url: &ValidUrl) -> String
fn valid_url_is_secure(url: &ValidUrl) -> Bool
fn valid_url_origin(url: &ValidUrl) -> String
fn valid_capability_name_ok(name: &String) -> Bool
fn valid_capability_new(name: &String, scope: &String, issued_at: Int, expires_at: Int) -> ValidCapability
fn valid_capability_is_valid(cap: &ValidCapability) -> Bool
fn valid_capability_is_active(cap: &ValidCapability, now: Int) -> Bool
fn valid_capability_remaining(cap: &ValidCapability, now: Int) -> Int
fn valid_capability_revoke(cap: &mut ValidCapability) -> Bool
fn valid_capability_allows(cap: &ValidCapability, name: &String, scope: &String, now: Int) -> Bool
fn valid_int_new(value: Int, lo: Int, hi: Int) -> ValidInt
fn valid_percent_new(value: Int) -> ValidInt
fn valid_int_is_valid(v: &ValidInt) -> Bool
fn valid_int_value_or(v: &ValidInt, fallback: Int) -> Int
fn valid_text_new(s: &String, max_len: Int) -> ValidText
fn valid_text_is_valid(t: &ValidText) -> Bool
fn valid_text_value(t: &ValidText) -> String
fn valid_closeable_open(id: Int, kind: &String, label: &String) -> ValidCloseable
fn valid_closeable_is_open(r: &ValidCloseable) -> Bool
fn valid_closeable_is_closed(r: &ValidCloseable) -> Bool
fn valid_closeable_use(r: &mut ValidCloseable) -> Bool
fn valid_closeable_close(r: &mut ValidCloseable) -> Bool
fn valid_closeable_leaks(items: &List<ValidCloseable>) -> List<String>
fn valid_with_closeable(id: Int, kind: &String, label: &String, body: fn(&mut ValidCloseable) -> Int) -> ValidScopedResult
fn valid_ipv4_invalid(error: Int) -> ValidIpv4
fn valid_ipv4_parse(s: &String) -> ValidIpv4
fn valid_ipv4_is_valid(ip: &ValidIpv4) -> Bool
fn valid_ipv4_to_string(ip: &ValidIpv4) -> String
fn valid_ipv4_to_int(ip: &ValidIpv4) -> Int
fn valid_ipv4_from_int(value: Int) -> ValidIpv4
fn valid_ipv4_is_private(ip: &ValidIpv4) -> Bool
fn valid_ipv4_is_loopback(ip: &ValidIpv4) -> Bool
fn valid_ipv4_is_link_local(ip: &ValidIpv4) -> Bool
fn valid_ipv4_is_multicast(ip: &ValidIpv4) -> Bool
fn valid_hex_value(b: Int) -> Int
fn valid_uuid_is_valid(s: &String) -> Bool
fn valid_uuid_version(s: &String) -> Int
fn valid_uuid_normalize(s: &String) -> String
fn valid_slug_is_valid(s: &String) -> Bool
fn valid_slugify_fold(cp: Int) -> String
fn valid_slugify(s: &String) -> String
fn valid_semver_invalid(error: Int) -> ValidSemver
fn valid_semver_number(part: &String) -> Int
fn valid_semver_identifiers_ok(text: &String, numeric_no_leading_zero: Bool) -> Bool
fn valid_semver_parse(s: &String) -> ValidSemver
fn valid_semver_is_valid(v: &ValidSemver) -> Bool
fn valid_semver_to_string(v: &ValidSemver) -> String
fn valid_semver_is_numeric(part: &String) -> Bool
fn valid_semver_compare(a: &ValidSemver, b: &ValidSemver) -> Int
fn valid_color_parse(s: &String) -> ValidColor
fn valid_color_is_valid(c: &ValidColor) -> Bool
fn valid_luhn_is_valid(s: &String) -> Bool
fn valid_iban_is_valid(s: &String) -> Bool
fn valid_upper_byte_check(b: Int) -> Int
fn valid_password_strength(s: &String) -> Int
fn valid_isbn10_is_valid(s: &String) -> Bool
fn valid_ean13_is_valid(s: &String) -> Bool
fn valid_isbn13_is_valid(s: &String) -> Bool
```
