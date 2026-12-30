# `std/cat2_news.yev`

cat2: news domain library (written in YEV, category sweep group2).
Public name: `news` (closure70-b alias; the file
and API keep their historical `cat2_news` names for
compatibility -- import `std/cat2_news.yev`).
RSS 2.0 and Atom feed parsing on top of std/xml.yev, de-duplication
and keyword filtering. Fetching is the caller's job (std/api_client
for HTTPS JSON/RSS bodies, std/http for local feeds).

## Status

**(3) not yet complete in the documents' full sense** — component `news`; audit basis: category-sweep group 2; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat2_news.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat2_news.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat2_news.yev (see docs/std/cat2_news.md).
// Build and run: yevc run examples/std/cat2_news.yev
// Expected stdout:
// items=2
// first=YEV ships
// filtered=1
import "../../std/cat2_news.yev";
fn main() -> Int {
    let feed = "<rss version=\"2.0\"><channel><item><title>YEV ships</title><link>https://example.test/1</link><pubDate>today</pubDate></item><item><title>Other</title><link>https://example.test/2</link></item></channel></rss>";
    let items = cat2_news_parse_feed(&feed, &"wire");
    println("items=" + to_string(items.len()));
    println("first=" + items[0].title);
    println("filtered=" + to_string(cat2_news_filter_keyword(&items, &"YEV").len()));
    return 0;
}
```

Output:

```output
items=2
first=YEV ships
filtered=1
```

## Types

- `struct Cat2NewsItem`

## Functions

8 top-level functions. Methods on the types above are documented by their declarations in `std/cat2_news.yev` and by `yevc doc std/cat2_news.yev`.

```text
fn cat2_news_copy(s: &String) -> String
fn cat2_news_child_text(node: &XmlNode, name: &String) -> String
fn cat2_news_item_from_rss(node: &XmlNode, source: &String) -> Cat2NewsItem
fn cat2_news_item_from_atom(node: &XmlNode, source: &String) -> Cat2NewsItem
fn cat2_news_parse_feed(xml_text: &String, source: &String) -> List<Cat2NewsItem>
fn cat2_news_dedupe(items: &List<Cat2NewsItem>) -> List<Cat2NewsItem>
fn cat2_news_contains(text: &String, needle: &String) -> Bool
fn cat2_news_filter_keyword(items: &List<Cat2NewsItem>, keyword: &String) -> List<Cat2NewsItem>
```
