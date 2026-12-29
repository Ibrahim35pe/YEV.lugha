# `std/cat2_news.yev`

cat2: news domain library (written in YEV, category sweep group2).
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

No runnable example yet: `examples/std/cat2_news.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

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
