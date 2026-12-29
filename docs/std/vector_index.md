# `std/vector_index.yev`

YEV standard library: local vector search / embeddings
index (written in YEV).

Why: every large ecosystem now ships a local vector
store for semantic search and RAG (FAISS, hnswlib,
sqlite-vec, LanceDB, pgvector). YEV had cosine/top-k
helpers in std/ai.yev and TF-IDF/BM25 text retrieval in
std/cat4_ai_text.yev, but no index over dense vectors:
no approximate search, no quantization, no persistence,
and no way to turn text into a vector locally. An app
that received embeddings from any model had to scan
them by hand.

What is here:
* vecidx_embed_text: a deterministic local text
embedding (signed feature hashing over normalized
word + character-trigram features, Arabic-aware:
diacritics/tatweel stripped, alef/ya/ta-marbuta
folded). Honest scope: this is a hashing embedding,
not a trained neural model -- it captures lexical
overlap, like a compact TF-IDF. The index itself is
model-agnostic: add vectors from any embedding
model (local or API) and search them the same way.
* Exact cosine search (the recall baseline) and IVF
approximate search: k-means partitioning (trained
in YEV, deterministic seed), probe the nprobe
nearest cells only. Search reports how many vectors
were actually scanned, so the speed/recall trade is
measured, not claimed.
* Metadata tag filtering during search.
* Int8 scalar quantization (per-vector scale) with
dequantization, for compact storage.
* Binary serialization (exact float64 and quantized
forms) with strict validation on load.

Vectors are L2-normalized on insert; cosine similarity
is then a dot product. Scores are reported in
milli-units (1000 = identical direction).

## Status

**(3) not yet complete in the documents' full sense** — component `ai`; audit basis: new unit (2026-12-29); named remainders in its header remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/vector_index.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/vector_index.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/vector_index.yev (see
// docs/std/vector_index.md). Build and run:
// yevc run examples/std/vector_index.yev
// Expected stdout:
// top=cats
// scanned=3
import "../../std/vector_index.yev";

fn main() -> Int {
    var index = vecidx_new(256);
    vecidx_add_text(&mut index, &"cats", &"animals", &"القطط تحب النوم واللعب");
    vecidx_add_text(&mut index, &"space", &"science", &"القمر والنجوم في الفضاء");
    vecidx_add_text(&mut index, &"cooking", &"food", &"وصفة طبخ الأرز والدجاج");
    let result = vecidx_search_text(&index, &"قطط تلعب وتنام", 1, 0, &"");
    println("top=" + result.hits[0].id);
    println("scanned=" + to_string(result.scanned));
    return 0;
}
```

Output:

```output
top=cats
scanned=3
```

## Types

- `struct VecIndex`
- `struct VecHit`
- `struct VecSearchResult`
- `struct VecQuantized`
- `struct VecReader`
- `struct VecLoadResult`

## Functions

36 top-level functions. Methods on the types above are documented by their declarations in `std/vector_index.yev` and by `yevc doc std/vector_index.yev`.

```text
fn vecidx_sqrt(x: Float) -> Float
fn vecidx_normalize(vector: &List<Float>) -> List<Float>
fn vecidx_dot(a: &List<Float>, b: &List<Float>) -> Float
fn vecidx_cosine_milli(a: &List<Float>, b: &List<Float>) -> Int
fn vecidx_score_milli(score: Float) -> Int
fn vecidx_float_to_int(value: Float) -> Int
fn vecidx_codepoint(text: &String, at: Int) -> (Int, Int)
fn vecidx_normalize_codepoint(cp: Int) -> Int
fn vecidx_is_word_codepoint(cp: Int) -> Bool
fn vecidx_hash_feature(cps: &List<Int>, salt: Int) -> Int
fn vecidx_add_feature(out: & mut List<Float>, cps: &List<Int>, salt: Int, weight: Float) -> Unit
fn vecidx_embed_text(text: &String, dim: Int) -> List<Float>
fn vecidx_new(dim: Int) -> VecIndex
fn vecidx_add(index: & mut VecIndex, id: &String, tag: &String, vector: &List<Float>) -> Bool
fn vecidx_nearest_centroid(index: &VecIndex, vector: &List<Float>) -> Int
fn vecidx_rand(state: & mut List<Int>) -> Int
fn vecidx_train(index: & mut VecIndex, nlist: Int, iterations: Int, seed: Int) -> Int
fn vecidx_clone_vector(vector: &List<Float>) -> List<Float>
fn vecidx_rank( index: &VecIndex, query: &List<Float>, candidates: &List<Int>, k: Int ) -> VecSearchResult
fn vecidx_clone_hit(hit: &VecHit) -> VecHit
fn vecidx_search_exact( index: &VecIndex, query: &List<Float>, k: Int, tag_filter: &String ) -> VecSearchResult
fn vecidx_search( index: &VecIndex, query: &List<Float>, k: Int, nprobe: Int, tag_filter: &String ) -> VecSearchResult
fn vecidx_search_text( index: &VecIndex, text: &String, k: Int, nprobe: Int, tag_filter: &String ) -> VecSearchResult
fn vecidx_add_text(index: & mut VecIndex, id: &String, tag: &String, text: &String) -> Bool
fn vecidx_quantize(vector: &List<Float>) -> VecQuantized
fn vecidx_dequantize(quantized: &VecQuantized) -> List<Float>
fn vecidx_write_u32le(out: & mut List<Int>, value: Int) -> Unit
fn vecidx_write_u16le(out: & mut List<Int>, value: Int) -> Unit
fn vecidx_write_f64le(out: & mut List<Int>, value: Float) -> Unit
fn vecidx_serialize(index: &VecIndex, quantized: Bool) -> List<Int>
fn vecidx_read_u32le(reader: & mut VecReader) -> Int
fn vecidx_read_u16le(reader: & mut VecReader) -> Int
fn vecidx_read_f64le(reader: & mut VecReader) -> Float
fn vecidx_read_text(reader: & mut VecReader, len: Int) -> String
fn vecidx_deserialize(data: &List<Int>) -> VecLoadResult
fn vecidx_clone_bytes(data: &List<Int>) -> List<Int>
```
