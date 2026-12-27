# `std/net_idna.yev`

YEV standard library: IDNA / UTS #46 domain processing
(written in YEV) -- closure stage 11.

The wave-12/13 network remainder list named: full
UTS #46 IDNA (mapping table, bidi/joiner/context rules,
full case folding) and AArch64 non-ASCII IDNA encoding.
The runtime encoder is x86-64 assembly; this unit puts
the whole processing in YEV itself, so every target --
AArch64 included -- gets the same behaviour by calling
it before dialing, and the mapping is the full case
folding of std/text.yev (ß -> ss under transitional
processing, final sigma, dotted capital I) plus NFC,
not the old runtime subset. Since closure34a the
x86-64 runtime itself does full UTS #46 in the resolver
path; this unit remains the portable YEV surface (and
the AArch64 path) with the declared subset below.

What is implemented, honestly scoped:
* RFC 3492 punycode encode/decode for a label.
* UTS #46 processing: map (full case fold in
transitional mode; nontransitional keeps ß and ς as
deviation characters), ideographic/fullwidth dot
mapping, NFC normalization, then validation and
punycode conversion per label.
* Validation: label/total length, LDH rule for ASCII,
leading/trailing hyphen, "--" in positions 3-4
reserved for A-labels, no empty labels (except a
single trailing root dot), no controls/spaces/
underscore in strict mode, ZWJ/ZWNJ not at label
edges, and the RFC 5893 bidi rules in the form
UTS #46 applies them (first character decides RTL
vs LTR label; RTL labels may not contain L or
European-number-then-AN mixes, etc. -- see
ni_bidi_ok for the exact rules enforced).
* A-label validation on decode: xn-- must decode,
re-encode identically, and the U-label must pass
the same validation (no spoofed A-labels).

Declared subset: the mapping step is case folding + NFC
+ the dot/width mappings named above, not a byte-for-
byte copy of IdnaMappingTable.txt; characters whose
UTS #46 status is "disallowed" beyond the classes
checked here (e.g. some symbols) are caught by the
general-category check in ni_label_ok, which rejects
controls, format chars other than ZWJ/ZWNJ, private
use, noncharacters and unassigned-looking planes are
NOT checked (no derived table here). That boundary is
named, not hidden.

## Status

**(3) not yet complete in the documents' full sense** — component `net_idna`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/net_idna.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/net_idna.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/net_idna.yev (see docs/std/net_idna.md).
// Build and run: yevc run examples/std/net_idna.yev
// Expected stdout:
// ascii=xn--bcher-kva.de
import "../../std/net_idna.yev";

fn main() -> Int {
    let options = ni_options_default();
    println("ascii=" + ni_to_ascii(&"bücher.de", &options).value);
    return 0;
}
```

Output:

```output
ascii=xn--bcher-kva.de
```

## Types

- `struct NiDecode`
- `struct NiOptions`
- `struct NiResult`

## Functions

20 top-level functions. Methods on the types above are documented by their declarations in `std/net_idna.yev` and by `yevc doc std/net_idna.yev`.

```text
fn ni_copy_str(s: &String) -> String
fn ni_codepoints(s: &String) -> List<Int>
fn ni_from_codepoints(cps: &List<Int>) -> String
fn ni_puny_digit(d: Int) -> Int
fn ni_puny_value(b: Int) -> Int
fn ni_adapt(delta_in: Int, numpoints: Int, first: Bool) -> Int
fn ni_punycode_encode(cps: &List<Int>) -> String
fn ni_punycode_decode(text: &String) -> NiDecode
fn ni_options_default() -> NiOptions
fn ni_error(message: &String) -> NiResult
fn ni_map_label(label: &String, transitional: Bool) -> String
fn ni_is_rtl_letter(cp: Int) -> Bool
fn ni_is_an_digit(cp: Int) -> Bool
fn ni_is_en_digit(cp: Int) -> Bool
fn ni_bidi_ok(cps: &List<Int>) -> Bool
fn ni_label_error(label: &String, strict: Bool) -> String
fn ni_split_domain(domain: &String) -> List<String>
fn ni_is_ascii(s: &String) -> Bool
fn ni_to_ascii(domain: &String, options: &NiOptions) -> NiResult
fn ni_to_unicode(domain: &String, options: &NiOptions) -> NiResult
```
