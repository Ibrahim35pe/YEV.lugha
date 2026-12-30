# `std/cat4_ai_text.yev`

YEV category-sweep group 4 (AI): text retrieval --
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
// docs=3
// tfidf=0
// bm25=1
// token=المدرسه
import "../../std/cat4_ai_text.yev";

fn main() -> Int {
    var docs: List<String> = [
        "yev is a programming language",
        "القاهرة عاصمة مصر",
        "cooking recipes and food"
    ];
    let index = cat4_text_index(&docs);
    println("docs=" + to_string(index.doc_count));
    println("tfidf=" + to_string(cat4_tfidf_search(&index, &"programming", 2)[0].doc));
    println("bm25=" + to_string(cat4_bm25_search(&index, &"القاهرة", 2)[0].doc));
    println("token=" + cat4_tokenize(&"المدرسة")[0]);
    return 0;
}
```

Output:

```output
docs=3
tfidf=0
bm25=1
token=المدرسه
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
