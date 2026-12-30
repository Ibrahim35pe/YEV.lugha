# `std/cat4_ai_text.yev`

YEV category-sweep group 4 (AI): text retrieval --
Public name: `ai_text_search` (closure70-b alias; the file
and API keep their historical `cat4_ai_text` names for
compatibility -- import `std/cat4_ai_text.yev`).
TF-IDF vectorisation + cosine search and BM25 ranking,
the capability scikit-learn's TfidfVectorizer and
search engines (Elasticsearch/Lucene) provide and YEV
lacked (sweep: zero tfidf/bm25 in std/; std/ai had
cosine/top-k/chunking over caller-supplied vectors but
no way to turn documents into vectors). This is the
local, offline half of RAG: index Arabic/English
documents on-device, retrieve the relevant ones, then
hand them to whatever model std/ai gates.

Tokenisation is UTF-8-safe (bytes, never mid-character
slices) and Arabic-aware: tatweel and vowel marks are
dropped and the common letter variants are folded
(أ إ آ -> ا, ة -> ه, ى -> ي) so "المدرسة" and
"المدرسه" meet in the index, the same normalisation
Arabic search analysers apply. English is lowercased.
No stemming is claimed: "كتاب/كتب" stay distinct,
documented rather than silently approximated.

Scoring, exactly as published:
tf-idf: tf = count/doc_len,
idf = ln((1+N)/(1+df)) + 1 (sklearn smooth_idf),
vectors L2-normalised, cosine similarity.
BM25:   k1=1.2, b=0.75,
idf = ln(1 + (N-df+0.5)/(df+0.5)) (Lucene form).
Scores are returned per-mille (score_milli) so callers
and tests compare exact integers, like std/ai.

## Status

**(3) not yet complete in the documents' full sense** — component `ai`; audit basis: category-sweep group 4; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat4_ai_text.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat4_ai_text.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat4_ai_text.yev (see docs/std/cat4_ai_text.md).
// Build and run: yevc run examples/std/cat4_ai_text.yev
// Expected stdout:
// hits=2
// top_is_compiler_doc=true
// bm25_top=1
// tokens=2
import "../../std/cat4_ai_text.yev";
fn main() -> Int {
    var docs: List<String> = [];
    docs.push("yev language compiler native");
    docs.push("cooking recipes kitchen food");
    docs.push("native compiler performance language");
    let index = cat4_text_index(&docs);
    let hits = cat4_tfidf_search(&index, &"native compiler", 2);
    println("hits=" + to_string(hits.len()));
    println("top_is_compiler_doc=" + to_string(hits[0].doc != 1));
    let bm = cat4_bm25_search(&index, &"cooking", 1);
    println("bm25_top=" + to_string(bm[0].doc));
    println("tokens=" + to_string(cat4_tokenize(&"المدرسة جميلة").len()));
    return 0;
}
```

Output:

```output
hits=2
top_is_compiler_doc=true
bm25_top=1
tokens=2
```

## Types

- `struct Cat4TextIndex`
- `struct Cat4Hit`

## Functions

10 top-level functions. Methods on the types above are documented by their declarations in `std/cat4_ai_text.yev` and by `yevc doc std/cat4_ai_text.yev`.

```text
fn cat4_decode_cp(s: &String, i: Int) -> List<Int>
fn cat4_encode_cp(cp: Int) -> String
fn cat4_fold_cp(cp: Int) -> Int
fn cat4_is_token_cp(cp: Int) -> Bool
fn cat4_tokenize(text: &String) -> List<String>
fn cat4_vocab_index(vocab: &List<String>, token: &String) -> Int
fn cat4_text_index(docs: &List<String>) -> Cat4TextIndex
fn cat4_rank(scores: &List<Float>, k: Int) -> List<Cat4Hit>
fn cat4_tfidf_search(index: &Cat4TextIndex, query: &String, k: Int) -> List<Cat4Hit>
fn cat4_bm25_search(index: &Cat4TextIndex, query: &String, k: Int) -> List<Cat4Hit>
```
