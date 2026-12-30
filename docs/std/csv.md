# `std/csv.yev`

YEV standard library: CSV parse/format (written in YEV).
RFC 4180 style: comma separator, double-quoted fields may contain
commas, quotes (doubled) and newlines; rows end with LF or CRLF.

Strictness policy (changed from the earlier best-effort version):
malformed quoting is an Err, never silently accepted -- a quote in
the middle of an unquoted field, characters after a closing quote
other than a comma/newline, and an unterminated quoted field all
reject the whole document. A leading UTF-8 BOM is stripped.
csv_format rejects a zero-field row with Err: CSV cannot
distinguish it from a one-empty-field row, so formatting it would
not round-trip.

Closure pass (yev.data, spec 20.8): input and formatted fields
must be valid UTF-8 text with no NUL byte (Python csv raises
"line contains NUL"); both used to pass through silently.
Ragged rows still parse/format like Python csv -- rejecting
them is a schema decision (std/data.yev data_validate_csv).

## Status

**(3) not yet complete in the documents' full sense** — component `csv`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/csv.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/csv.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/csv.yev (see docs/std/csv.md).
// Build and run: yevc run examples/std/csv.yev
// Expected stdout:
// rows=3
// first=ali=90
// formatted="a,b",c
import "../../std/csv.yev";

fn main() -> Int {
    match csv_parse(&"name,score\nali,90\nsara,95\n") {
        Ok(rows) => {
            println("rows=" + to_string(rows.len()));
            println("first=" + rows[1][0] + "=" + rows[1][1]);
        },
        Err(e) => println("error=" + e),
    };
    match csv_format_row(&["a,b", "c"]) {
        Ok(line) => println("formatted=" + line),
        Err(e) => println("error=" + e),
    };
    return 0;
}
```

Output:

```output
rows=3
first=ali=90
formatted="a,b",c
```

## Types

- `struct CsvTable`

## Constants

`CSV_QUOTE_MINIMAL`, `CSV_QUOTE_ALL`, `CSV_QUOTE_NONNUMERIC`, `CSV_QUOTE_NONE`

## Functions

31 top-level functions. Methods on the types above are documented by their declarations in `std/csv.yev` and by `yevc doc std/csv.yev`.

```text
fn csv_join_pieces(parts: List<String>) -> String
fn csv_utf8_valid(s: &String) -> Bool
fn csv_text_error(s: &String) -> String
fn csv_parse(s: &String) -> Result<List<List<String> >, String>
fn csv_parse_line(s: &String) -> Result<List<String>, String>
fn csv_needs_quotes(s: &String) -> Bool
fn csv_escape_field(s: &String) -> String
fn csv_format_row(row: &List<String>) -> Result<String, String>
fn csv_format(rows: &List<List<String> >) -> Result<String, String>
fn csv_delimiter_ok(delim: Int) -> Bool
fn csv_parse_delimited(s: &String, delim: Int) -> Result<List<List<String> >, String>
fn csv_escape_field_delimited(s: &String, delim: Int) -> String
fn csv_format_delimited(rows: &List<List<String> >, delim: Int) -> Result<String, String>
fn csv_format_quoted(rows: &List<List<String> >) -> Result<String, String>
fn csv_is_rectangular(rows: &List<List<String> >) -> Bool
fn csv_table_from_rows(rows: &List<List<String> >) -> Result<CsvTable, String>
fn csv_parse_table(s: &String) -> Result<CsvTable, String>
fn csv_table_column_index(table: &CsvTable, name: &String) -> Int
fn csv_table_get(table: &CsvTable, row: Int, column: &String) -> Option<String>
fn csv_table_column(table: &CsvTable, name: &String) -> Option<List<String> >
fn csv_format_table(table: &CsvTable) -> Result<String, String>
fn csv_sniff_delimiter(s: &String) -> Int
fn csv_codepoint_at(s: &String, i: Int) -> (Int, Int)
fn csv_digit_width(s: &String, i: Int) -> Int
fn csv_is_unicode_space(cp: Int) -> Bool
fn csv_scan_digits(s: &String, start: Int) -> Int
fn csv_field_is_number(s: &String) -> Bool
fn csv_quote_field(s: &String) -> String
fn csv_format_quoting(rows: &List<List<String> >, mode: Int, terminator: &String) -> Result<String, String>
fn csv_format_crlf(rows: &List<List<String> >) -> Result<String, String>
fn csv_parse_limited(s: &String, max_bytes: Int) -> Result<List<List<String> >, String>
```
