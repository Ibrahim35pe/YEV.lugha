# `std/ml.yev`

YEV ML engine (written in YEV): small, real, trainable models --
least-squares linear regression, multi-feature regression and
binary logistic regression trained by gradient descent, kNN,
CART decision tree and Gaussian naive Bayes classification,
k-means clustering, PCA dimensionality reduction, a fitted
standard scaler, k-fold cross-validation and honest evaluation
metrics, plus the small dense-matrix algebra they need.
Everything is deterministic: same data in, same model out
(no randomness anywhere; splits use a seeded shuffle).

Closure stage 3 adds a one-hidden-layer MLP (tanh/sigmoid,
backprop), linear SVM (Pegasos), RBF kernel SVM (dual
coordinate ascent, <=2000 points), random forest (bagged CART
with OOB accuracy; no per-split feature subsampling),
gradient boosting (squared-loss regression trees), sparse
vectors, kNN/tree grid search over CV, and text serialisation
for linear/SVM/k-means/MLP models (micro-unit integers,
recovered to 1e-6). Scope, honestly: dense Float data that
fits in memory, no GPU, no general autograd, no external
model runtime (ONNX etc. -- the spec ML engine's
trusted-backend story is not this file), sparse training
beyond sparse vector ops is not included. Invalid shapes
never crash: constructors/trainers return models with
trained=false (or 0x0 matrices), predictors return 0 / -1 as
documented per function, and metrics on mismatched input
return a documented sentinel rather than a plausible number.

## Status

**(3) not yet complete in the documents' full sense** — component `ml`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/ml.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/ml.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/ml.yev (see docs/std/ml.md).
// Build and run: yevc run examples/std/ml.yev
// Expected stdout:
// mean=2.5
// dot=30
// sigmoid0=0.5
import "../../std/ml.yev";

fn main() -> Int {
    let xs = [1.0, 2.0, 3.0, 4.0];
    println("mean=" + to_string(ml_mean(&xs)));
    println("dot=" + to_string(ml_dot(&xs, &xs)));
    println("sigmoid0=" + to_string(ml_sigmoid(0.0)));
    return 0;
}
```

Output:

```output
mean=2.5
dot=30
sigmoid0=0.5
```

## Types

- `struct MlMatrix`
- `struct MlLinearModel`
- `struct MlMultiModel`
- `struct MlLogisticModel`
- `struct MlKnnModel`
- `struct MlTreeModel`
- `struct MlKMeansModel`
- `struct MlScaler`
- `struct MlNaiveBayesModel`
- `struct MlPcaModel`
- `struct MlMlpModel`
- `struct MlSvmModel`
- `struct MlKernelSvmModel`
- `struct MlForestModel`
- `struct MlRegTree`
- `struct MlBoostModel`
- `struct MlSparseVector`
- `struct MlGridResult`
- `struct MlTape`
- `struct MlOnnxTensor`
- `struct MlOnnxNode`
- `struct MlOnnxModel`
- `struct MlOnnxResult`
- `struct MlProtoReader`
- `struct MlOnnxStore`
- `struct MlOnnxGraph`
- `struct MlTensorTape`
- `struct Ml27TrainingInfo`
- `struct MlOnnxTrainResult`

## Functions

296 top-level functions. Methods on the types above are documented by their declarations in `std/ml.yev` and by `yevc doc std/ml.yev`.

```text
fn ml_slice_boundary(data: &String, at: Int) -> Bool
fn ml_byte_slice(data: &String, start: Int, end: Int) -> String
fn ml_join_pieces(parts: List<String>) -> String
fn ml_abs(x: Float) -> Float
fn ml_sqrt(x: Float) -> Float
fn ml_exp(x: Float) -> Float
fn ml_sigmoid(x: Float) -> Float
fn ml_mean(xs: &List<Float>) -> Float
fn ml_stddev(xs: &List<Float>) -> Float
fn ml_normalize(xs: &List<Float>) -> List<Float>
fn ml_dot(a: &List<Float>, b: &List<Float>) -> Float
fn ml_norm(a: &List<Float>) -> Float
fn ml_distance(a: &List<Float>, b: &List<Float>) -> Float
fn ml_matrix_empty() -> MlMatrix
fn ml_matrix_zeros(rows: Int, cols: Int) -> MlMatrix
fn ml_matrix_identity(n: Int) -> MlMatrix
fn ml_matrix_from(rows: Int, cols: Int, data: &List<Float>) -> MlMatrix
fn ml_matrix_valid(m: &MlMatrix) -> Bool
fn ml_matrix_get(m: &MlMatrix, row: Int, col: Int) -> Float
fn ml_matrix_set(m: &mut MlMatrix, row: Int, col: Int, value: Float) -> Bool
fn ml_matrix_add(a: &MlMatrix, b: &MlMatrix) -> MlMatrix
fn ml_matrix_scale(a: &MlMatrix, factor: Float) -> MlMatrix
fn ml_matrix_transpose(a: &MlMatrix) -> MlMatrix
fn ml_matrix_mul(a: &MlMatrix, b: &MlMatrix) -> MlMatrix
fn ml_matrix_vec_mul(a: &MlMatrix, v: &List<Float>) -> List<Float>
fn ml_linear_untrained() -> MlLinearModel
fn ml_linear_train(xs: &List<Float>, ys: &List<Float>) -> MlLinearModel
fn ml_linear_predict(model: &MlLinearModel, x: Float) -> Float
fn ml_multi_untrained() -> MlMultiModel
fn ml_multi_predict(model: &MlMultiModel, x: &List<Float>) -> Float
fn ml_multi_train(features: &List<List<Float>>, ys: &List<Float>, learning_rate: Float, epochs: Int) -> MlMultiModel
fn ml_logistic_untrained() -> MlLogisticModel
fn ml_logistic_probability(model: &MlLogisticModel, x: &List<Float>) -> Float
fn ml_logistic_predict(model: &MlLogisticModel, x: &List<Float>) -> Int
fn ml_logistic_train(features: &List<List<Float>>, labels: &List<Int>, learning_rate: Float, epochs: Int) -> MlLogisticModel
fn ml_knn_untrained() -> MlKnnModel
fn ml_knn_train(features: &List<List<Float>>, labels: &List<Int>, k: Int) -> MlKnnModel
fn ml_knn_neighbours(model: &MlKnnModel, x: &List<Float>) -> List<Int>
fn ml_knn_predict(model: &MlKnnModel, x: &List<Float>) -> Int
fn ml_knn_vote_share_milli(model: &MlKnnModel, x: &List<Float>, label: Int) -> Int
fn ml_mse(predicted: &List<Float>, actual: &List<Float>) -> Float
fn ml_rmse(predicted: &List<Float>, actual: &List<Float>) -> Float
fn ml_mae(predicted: &List<Float>, actual: &List<Float>) -> Float
fn ml_accuracy_milli(predicted: &List<Int>, actual: &List<Int>) -> Int
fn ml_confusion(predicted: &List<Int>, actual: &List<Int>) -> List<Int>
fn ml_precision_milli(predicted: &List<Int>, actual: &List<Int>) -> Int
fn ml_recall_milli(predicted: &List<Int>, actual: &List<Int>) -> Int
fn ml_f1_milli(predicted: &List<Int>, actual: &List<Int>) -> Int
fn ml_test_indices(n: Int, every: Int, seed: Int) -> List<Int>
fn ml_poly_features(x: Float, degree: Int) -> List<Float>
fn ml_tree_untrained() -> MlTreeModel
fn ml_gini(labels: &List<Int>, indices: &List<Int>) -> Float
fn ml_majority_label(labels: &List<Int>, indices: &List<Int>) -> Int
fn ml_tree_build(model: &mut MlTreeModel, features: &List<List<Float>>, labels: &List<Int>, indices: &List<Int>, depth: Int, max_depth: Int, min_leaf: Int) -> Int
fn ml_tree_train(features: &List<List<Float>>, labels: &List<Int>, max_depth: Int, min_leaf: Int) -> MlTreeModel
fn ml_tree_predict(model: &MlTreeModel, x: &List<Float>) -> Int
fn ml_tree_node_count(model: &MlTreeModel) -> Int
fn ml_kmeans_untrained() -> MlKMeansModel
fn ml_sq_distance(a: &List<Float>, b: &List<Float>) -> Float
fn ml_copy_point(p: &List<Float>) -> List<Float>
fn ml_kmeans_train(points: &List<List<Float>>, k: Int, max_iter: Int) -> MlKMeansModel
fn ml_kmeans_predict(model: &MlKMeansModel, x: &List<Float>) -> Int
fn ml_ln(x: Float) -> Float
fn ml_data_dims(features: &List<List<Float>>) -> Int
fn ml_scaler_fit(features: &List<List<Float>>) -> MlScaler
fn ml_scaler_transform(scaler: &MlScaler, x: &List<Float>) -> List<Float>
fn ml_scaler_transform_all(scaler: &MlScaler, features: &List<List<Float>>) -> List<List<Float>>
fn ml_scaler_inverse(scaler: &MlScaler, x: &List<Float>) -> List<Float>
fn ml_nb_untrained() -> MlNaiveBayesModel
fn ml_nb_train(features: &List<List<Float>>, labels: &List<Int>) -> MlNaiveBayesModel
fn ml_nb_log_scores(model: &MlNaiveBayesModel, x: &List<Float>) -> List<Float>
fn ml_nb_predict(model: &MlNaiveBayesModel, x: &List<Float>) -> Int
fn ml_pca_unfitted() -> MlPcaModel
fn ml_orthogonalize(vec: &List<Float>, components: &List<List<Float>>) -> List<Float>
fn ml_pca_fit(features: &List<List<Float>>, n_components: Int) -> MlPcaModel
fn ml_pca_transform(model: &MlPcaModel, x: &List<Float>) -> List<Float>
fn ml_pca_explained_ratio(model: &MlPcaModel) -> List<Float>
fn ml_cv_tree_accuracy_milli(features: &List<List<Float>>, labels: &List<Int>, folds: Int, max_depth: Int, min_leaf: Int) -> Int
fn ml_cv_knn_accuracy_milli(features: &List<List<Float>>, labels: &List<Int>, folds: Int, k: Int) -> Int
fn ml_r2_score(predicted: &List<Float>, actual: &List<Float>) -> Float
fn ml_log_loss(probabilities: &List<Float>, labels: &List<Int>) -> Float
fn ml_tree_serialize(model: &MlTreeModel) -> String
fn ml_parse_int_at(s: &String, pos: Int) -> List<Int>
fn ml_tree_deserialize(text: &String) -> MlTreeModel
fn ml_rng_next(state: &mut List<Int>) -> Float
fn ml_tanh(x: Float) -> Float
fn ml_mlp_untrained() -> MlMlpModel
fn ml_mlp_probability(model: &MlMlpModel, x: &List<Float>) -> Float
fn ml_mlp_predict(model: &MlMlpModel, x: &List<Float>) -> Int
fn ml_mlp_train(features: &List<List<Float>>, labels: &List<Int>, hidden: Int, epochs: Int, learning_rate: Float, l2: Float, seed: Int) -> MlMlpModel
fn ml_svm_untrained() -> MlSvmModel
fn ml_svm_margin(model: &MlSvmModel, x: &List<Float>) -> Float
fn ml_svm_predict(model: &MlSvmModel, x: &List<Float>) -> Int
fn ml_svm_train(features: &List<List<Float>>, labels: &List<Int>, lambda: Float, epochs: Int) -> MlSvmModel
fn ml_kernel_svm_untrained() -> MlKernelSvmModel
fn ml_rbf(a: &List<Float>, b: &List<Float>, gamma: Float) -> Float
fn ml_kernel_svm_margin(model: &MlKernelSvmModel, x: &List<Float>) -> Float
fn ml_kernel_svm_predict(model: &MlKernelSvmModel, x: &List<Float>) -> Int
fn ml_kernel_svm_train(features: &List<List<Float>>, labels: &List<Int>, c: Float, gamma: Float, sweeps: Int) -> MlKernelSvmModel
fn ml_forest_untrained() -> MlForestModel
fn ml_forest_train(features: &List<List<Float>>, labels: &List<Int>, tree_count: Int, max_depth: Int, min_leaf: Int, seed: Int) -> MlForestModel
fn ml_majority_of(votes: &List<Int>) -> Int
fn ml_forest_predict(model: &MlForestModel, x: &List<Float>) -> Int
fn ml_forest_vote_share_milli(model: &MlForestModel, x: &List<Float>, label: Int) -> Int
fn ml_boost_untrained() -> MlBoostModel
fn ml_reg_tree_build(tree: &mut MlRegTree, features: &List<List<Float>>, targets: &List<Float>, indices: &List<Int>, depth: Int, max_depth: Int, min_leaf: Int) -> Int
fn ml_reg_tree_predict(tree: &MlRegTree, x: &List<Float>) -> Float
fn ml_boost_predict(model: &MlBoostModel, x: &List<Float>) -> Float
fn ml_boost_train(features: &List<List<Float>>, targets: &List<Float>, rounds: Int, learning_rate: Float, max_depth: Int, min_leaf: Int) -> MlBoostModel
fn ml_sparse_from_dense(x: &List<Float>) -> MlSparseVector
fn ml_sparse_to_dense(v: &MlSparseVector) -> List<Float>
fn ml_sparse_dot(a: &MlSparseVector, b: &MlSparseVector) -> Float
fn ml_sparse_dot_dense(a: &MlSparseVector, x: &List<Float>) -> Float
fn ml_sparse_norm(a: &MlSparseVector) -> Float
fn ml_grid_search_knn(features: &List<List<Float>>, labels: &List<Int>, candidates: &List<Int>, folds: Int) -> MlGridResult
fn ml_grid_search_tree(features: &List<List<Float>>, labels: &List<Int>, candidates: &List<Int>, folds: Int) -> MlGridResult
fn ml_micro(v: Float) -> Int
fn ml_join_ints(values: &List<Int>) -> String
fn ml_parse_ints(text: &String, start: Int, count: Int) -> List<Int>
fn ml_linear_serialize(weights: &List<Float>, bias: Float) -> String
fn ml_svm_serialize(model: &MlSvmModel) -> String
fn ml_svm_deserialize(text: &String) -> MlSvmModel
fn ml_kmeans_serialize(model: &MlKMeansModel) -> String
fn ml_kmeans_deserialize(text: &String) -> MlKMeansModel
fn ml_mlp_serialize(model: &MlMlpModel) -> String
fn ml_mlp_deserialize(text: &String) -> MlMlpModel
fn ml_sin(x: Float) -> Float
fn ml_cos(x: Float) -> Float
fn ml_pow_float(base: Float, exponent: Float) -> Float
fn ml_tape_new() -> MlTape
fn ml_tape_push(tape: &mut MlTape, op: Int, a: Int, b: Int, value: Float, aux: Float) -> Int
fn ml_tape_var(tape: &mut MlTape, value: Float) -> Int
fn ml_tape_const(tape: &mut MlTape, value: Float) -> Int
fn ml_tape_valid(tape: &MlTape, id: Int) -> Bool
fn ml_tape_value(tape: &MlTape, id: Int) -> Float
fn ml_tape_grad(tape: &MlTape, id: Int) -> Float
fn ml_tape_binary(tape: &mut MlTape, op: Int, a: Int, b: Int) -> Int
fn ml_tape_add(tape: &mut MlTape, a: Int, b: Int) -> Int
fn ml_tape_sub(tape: &mut MlTape, a: Int, b: Int) -> Int
fn ml_tape_mul(tape: &mut MlTape, a: Int, b: Int) -> Int
fn ml_tape_div(tape: &mut MlTape, a: Int, b: Int) -> Int
fn ml_tape_unary(tape: &mut MlTape, op: Int, a: Int) -> Int
fn ml_tape_neg(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_exp(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_log(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_sigmoid(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_tanh(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_relu(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_sqrt(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_sin(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_cos(tape: &mut MlTape, a: Int) -> Int
fn ml_tape_pow(tape: &mut MlTape, a: Int, exponent: Float) -> Int
fn ml_tape_scale(tape: &mut MlTape, a: Int, factor: Float) -> Int
fn ml_tape_sum(tape: &mut MlTape, ids: &List<Int>) -> Int
fn ml_tape_dot(tape: &mut MlTape, a: &List<Int>, b: &List<Int>) -> Int
fn ml_tape_mean(tape: &mut MlTape, ids: &List<Int>) -> Int
fn ml_tape_mse(tape: &mut MlTape, pred: &List<Int>, target: &List<Float>) -> Int
fn ml_tape_zero_grad(tape: &mut MlTape) -> Unit
fn ml_tape_backward(tape: &mut MlTape, output: Int) -> Bool
fn ml_onnx_bad_model(error: Int) -> MlOnnxModel
fn ml_onnx_bad_result(error: Int, detail: &String) -> MlOnnxResult
fn ml_proto_varint(r: &mut MlProtoReader) -> Int
fn ml_proto_skip(r: &mut MlProtoReader, wire: Int) -> Unit
fn ml_proto_sub(r: &mut MlProtoReader) -> MlProtoReader
fn ml_proto_string(r: &mut MlProtoReader) -> String
fn ml_pow2_int(n: Int) -> Float
fn ml_float_from_bits32(bits: Int) -> Float
fn ml_double_from_bits64(lo: Int, hi: Int) -> Float
fn ml_float16_from_bits(bits: Int) -> Float
fn ml_proto_fixed32_float(r: &mut MlProtoReader) -> Float
fn ml_proto_fixed64_double(r: &mut MlProtoReader) -> Float
fn ml_onnx_parse_decimal(s: &String) -> Int
fn ml_onnx_basename(s: &String) -> String
fn ml_onnx_parse_tensor(r: &mut MlProtoReader, error: &mut List<Int>, ext_names: &List<String>, ext_contents: &List<String>) -> MlOnnxTensor
fn ml_onnx_parse_sparse_tensor( r: &mut MlProtoReader, error: &mut List<Int>, ext_names: &List<String>, ext_contents: &List<String>) -> MlOnnxTensor
fn ml_onnx_parse_attribute(r: &mut MlProtoReader, node: &mut MlOnnxNode, error: &mut List<Int>, ext_names: &List<String>, ext_contents: &List<String>) -> Unit
fn ml_onnx_empty_node() -> MlOnnxNode
fn ml_onnx_parse_node(r: &mut MlProtoReader, error: &mut List<Int>, ext_names: &List<String>, ext_contents: &List<String>) -> MlOnnxNode
fn ml_onnx_parse_value_info_name( r: &mut MlProtoReader) -> String
fn ml_onnx_parse(data: &String) -> MlOnnxModel
fn ml_onnx_parse_with_external( data: &String, ext_names: &List<String>, ext_contents: &List<String>) -> MlOnnxModel
fn ml_onnx_store_index(store: &MlOnnxStore, name: &String) -> Int
fn ml_onnx_store_put(store: &mut MlOnnxStore, name: &String, shape: &List<Int>, data: &List<Float>) -> Unit
fn ml_onnx_store_put_typed(store: &mut MlOnnxStore, name: &String, shape: &List<Int>, data: &List<Float>, data_type: Int) -> Unit
fn ml_onnx_store_type(store: &MlOnnxStore, name: &String) -> Int
fn ml_onnx_numel(shape: &List<Int>) -> Int
fn ml_onnx_attr_int(node: &MlOnnxNode, name: &String, fallback: Int) -> Int
fn ml_onnx_attr_float(node: &MlOnnxNode, name: &String, fallback: Float) -> Float
fn ml_onnx_attr_ints(node: &MlOnnxNode, name: &String) -> List<Int>
fn ml_onnx_has_attr(node: &MlOnnxNode, name: &String) -> Bool
fn ml_onnx_broadcast_shape(a: &List<Int>, b: &List<Int>) -> List<Int>
fn ml_onnx_broadcast_offset(idx: Int, out_shape: &List<Int>, in_shape: &List<Int>) -> Int
fn ml_onnx_copy_shape(shape: &List<Int>) -> List<Int>
fn ml_onnx_copy_data(data: &List<Float>) -> List<Float>
fn ml_onnx_copy_strings(data: &List<String>) -> List<String>
fn ml_onnx_attr_string(node: &MlOnnxNode, name: &String, fallback: &String) -> String
fn ml_onnx_attr_ints_or(node: &MlOnnxNode, name: &String, fallback: &List<Int>) -> List<Int>
fn ml_onnx_floor_int(x: Float) -> Int
fn ml_onnx_coords(index: Int, shape: &List<Int>) -> List<Int>
fn ml_onnx_offset(coords: &List<Int>, shape: &List<Int>) -> Int
fn ml_onnx_erf(x: Float) -> Float
fn ml_onnx_round_even(x: Float) -> Float
fn ml_onnx_seq_index(store: &MlOnnxStore, name: &String) -> Int
fn ml_onnx_seq_put(store: &mut MlOnnxStore, name: &String, shapes: &List<List<Int>>, datas: &List<List<Float>>) -> Unit
fn ml_onnx_exec_sequence(store: &mut MlOnnxStore, node: &MlOnnxNode, detail: &mut List<String>) -> Int
fn ml_onnx_str_index(store: &MlOnnxStore, name: &String) -> Int
fn ml_onnx_str_put(store: &mut MlOnnxStore, name: &String, shape: &List<Int>, data: &List<String>) -> Unit
fn ml_onnx_empty_store() -> MlOnnxStore
fn ml_onnx_clone_store(parent: &MlOnnxStore) -> MlOnnxStore
fn ml_onnx_parse_graph(bytes: &String, ext_names: &List<String>, ext_contents: &List<String>) -> MlOnnxGraph
fn ml_onnx_run_graph(store: &mut MlOnnxStore, graph: &MlOnnxGraph, detail: &mut List<String>) -> Int
fn ml_onnx_copy_value(child: &MlOnnxStore, parent: &mut MlOnnxStore, from: &String, to: &String, detail: &mut List<String>) -> Int
fn ml_onnx_subgraph_index(node: &MlOnnxNode, name: &String) -> Int
fn ml_onnx_int_to_string(n: Int) -> String
fn ml27_big_from_int(v: Int) -> List<Int>
fn ml27_big_mul_small(b: &mut List<Int>, m: Int) -> Unit
fn ml27_big_len(b: &List<Int>) -> Int
fn ml27_big_cmp(a: &List<Int>, b: &List<Int>) -> Int
fn ml27_big_digits(b: &List<Int>) -> String
fn ml27_cmp_scaled(a: Int, pow10: Int, b: Int, pow2: Int) -> Int
fn ml27_round_half_even(y: Float) -> Int
fn ml27_round_to_precision(x: Float, bits: Int, emin: Int, emax: Int) -> Float
fn ml27_shortest_float(x: Float, bits: Int) -> String
fn ml_onnx_float_to_string_typed(x: Float, data_type: Int) -> String
fn ml_onnx_float_to_string(x: Float) -> String
fn ml_onnx_parse_float_string(s: &String, ok: &mut List<Bool>) -> Float
fn ml_onnx_stack_values(store: &mut MlOnnxStore, name: &String, kind: Int, shapes: &List<List<Int>>, datas: &List<List<Float>>, strdatas: &List<List<String>>, axis: Int, direction: Int, detail: &mut List<String>) -> Int
fn ml_onnx_slice_axis(shape: &List<Int>, data: &List<Float>, strdata: &List<String>, kind: Int, axis: Int, index: Int, out_shape: &mut List<Int>, out_data: &mut List<Float>, out_strings: &mut List<String>) -> Unit
fn ml_onnx_read_state(store: &MlOnnxStore, name: &String, at: Int, kinds: &mut List<Int>, shapes: &mut List<List<Int>>, datas: &mut List<List<Float>>, strdatas: &mut List<List<String>>, detail: &mut List<String>) -> Int
fn ml_onnx_write_state(store: &mut MlOnnxStore, name: &String, at: Int, kinds: &List<Int>, shapes: &List<List<Int>>, datas: &List<List<Float>>, strdatas: &List<List<String>>) -> Unit
fn ml_onnx_exec_string(store: &mut MlOnnxStore, node: &MlOnnxNode, detail: &mut List<String>) -> Int
fn ml_onnx_exec_control(store: &mut MlOnnxStore, node: &MlOnnxNode, detail: &mut List<String>) -> Int
fn ml_onnx_exec_node(store: &mut MlOnnxStore, node: &MlOnnxNode, detail: &mut List<String>) -> Int
fn ml_onnx_run_multi(model: &MlOnnxModel, names: &List<String>, shapes: &List<List<Int>>, datas: &List<List<Float>>) -> MlOnnxResult
fn ml_onnx_run_output(model: &MlOnnxModel, names: &List<String>, shapes: &List<List<Int>>, datas: &List<List<Float>>, wanted: &String) -> MlOnnxResult
fn ml_onnx_run_with_strings( model: &MlOnnxModel, names: &List<String>, shapes: &List<List<Int>>, datas: &List<List<Float>>, str_names: &List<String>, str_shapes: &List<List<Int>>, str_datas: &List<List<String>>, wanted: &String) -> MlOnnxResult
fn ml_onnx_run_full(model: &MlOnnxModel, names: &List<String>, shapes: &List<List<Int>>, datas: &List<List<Float>>, str_names: &List<String>, str_shapes: &List<List<Int>>, str_datas: &List<List<String>>, wanted: &String) -> MlOnnxResult
fn ml_onnx_run(model: &MlOnnxModel, input_name: &String, shape: &List<Int>, data: &List<Float>) -> MlOnnxResult
fn ml_onnx_import_run(bytes: &String, input_name: &String, shape: &List<Int>, data: &List<Float>) -> MlOnnxResult
fn ml_tt_new() -> MlTensorTape
fn ml_tt_push(tape: &mut MlTensorTape, op: Int, a: Int, b: Int, shape: &List<Int>, data: &List<Float>, aux: Float, aux_int: Int) -> Int
fn ml_tt_valid(tape: &MlTensorTape, id: Int) -> Bool
fn ml_tt_var(tape: &mut MlTensorTape, shape: &List<Int>, data: &List<Float>) -> Int
fn ml_tt_const(tape: &mut MlTensorTape, shape: &List<Int>, data: &List<Float>) -> Int
fn ml_tt_shape(tape: &MlTensorTape, id: Int) -> List<Int>
fn ml_tt_data(tape: &MlTensorTape, id: Int) -> List<Float>
fn ml_tt_grad(tape: &MlTensorTape, id: Int) -> List<Float>
fn ml_tt_binary(tape: &mut MlTensorTape, op: Int, a: Int, b: Int) -> Int
fn ml_tt_add(tape: &mut MlTensorTape, a: Int, b: Int) -> Int
fn ml_tt_sub(tape: &mut MlTensorTape, a: Int, b: Int) -> Int
fn ml_tt_mul(tape: &mut MlTensorTape, a: Int, b: Int) -> Int
fn ml_tt_div(tape: &mut MlTensorTape, a: Int, b: Int) -> Int
fn ml_tt_unary(tape: &mut MlTensorTape, op: Int, a: Int, aux: Float) -> Int
fn ml_tt_neg(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_exp(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_log(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_sigmoid(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_tanh(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_relu(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_sqrt(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_sin(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_cos(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_pow(tape: &mut MlTensorTape, a: Int, exponent: Float) -> Int
fn ml_tt_matmul(tape: &mut MlTensorTape, a: Int, b: Int) -> Int
fn ml_tt_transpose(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_reduce_all(tape: &mut MlTensorTape, op: Int, a: Int) -> Int
fn ml_tt_sum(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_mean(tape: &mut MlTensorTape, a: Int) -> Int
fn ml_tt_reshape(tape: &mut MlTensorTape, a: Int, shape: &List<Int>) -> Int
fn ml_tt_sum_axis(tape: &mut MlTensorTape, a: Int, axis_in: Int) -> Int
fn ml_tt_softmax(tape: &mut MlTensorTape, a: Int, axis_in: Int) -> Int
fn ml_tt_mse(tape: &mut MlTensorTape, pred: Int, target: &List<Float>) -> Int
fn ml_tt_conv2d(tape: &mut MlTensorTape, x: Int, w: Int, stride_h: Int, stride_w: Int, pad_h: Int, pad_w: Int, dil_h: Int, dil_w: Int, group: Int) -> Int
fn ml_tt_conv2d_simple(tape: &mut MlTensorTape, x: Int, w: Int) -> Int
fn ml_tt_maxpool2d(tape: &mut MlTensorTape, x: Int, kernel_h: Int, kernel_w: Int, stride_h: Int, stride_w: Int, pad_h: Int, pad_w: Int) -> Int
fn ml_tt_zero_grad(tape: &mut MlTensorTape) -> Unit
fn ml_tt_backward_seed(tape: &mut MlTensorTape, output: Int, seed: &List<Float>) -> Bool
fn ml_tt_backward(tape: &mut MlTensorTape, output: Int) -> Bool
fn ml27_tape_accum(tape: &mut MlTape, adj: &mut List<Int>, at: Int, contrib: Int) -> Unit
fn ml27_tape_gradient_nodes_limit( tape: &mut MlTape, output: Int, limit: Int) -> List<Int>
fn ml_tape_gradient_nodes(tape: &mut MlTape, output: Int) -> List<Int>
fn ml27_tape_hessian_vector_limit( tape: &mut MlTape, output: Int, wrts: &List<Int>, vector: &List<Float>, limit: Int) -> List<Float>
fn ml_tape_hessian_vector(tape: &mut MlTape, output: Int, wrts: &List<Int>, vector: &List<Float>) -> List<Float>
fn ml_tape_hessian(tape: &mut MlTape, output: Int, wrts: &List<Int>) -> List<List<Float>>
fn ml27_tt_const_scalar(tape: &mut MlTensorTape, value: Float) -> Int
fn ml27_tt_ones(tape: &mut MlTensorTape, shape: &List<Int>, value: Float) -> Int
fn ml27_tt_unbroadcast(tape: &mut MlTensorTape, g: Int, target: &List<Int>) -> Int
fn ml27_tt_accum(tape: &mut MlTensorTape, adj: &mut List<Int>, at: Int, contrib: Int) -> Unit
fn ml27_tt_gradient_nodes_limit( tape: &mut MlTensorTape, output: Int, limit: Int) -> List<Int>
fn ml_tt_gradient_nodes(tape: &mut MlTensorTape, output: Int) -> List<Int>
fn ml_tt_hessian_vector( tape: &mut MlTensorTape, output: Int, wrts: &List<Int>, vectors: &List<List<Float>>) -> List<List<Float>>
fn ml27_parse_string_entry( bytes: &String) -> List<String>
fn ml27_parse_training_info(bytes: &String) -> Ml27TrainingInfo
fn ml27_bad_train(error: Int, detail: &String) -> MlOnnxTrainResult
fn ml_onnx_training_run_at( model: &MlOnnxModel, index: Int, names: &List<String>, shapes: &List<List<Int>>, datas: &List<List<Float>>, steps: Int, wanted: &String) -> MlOnnxTrainResult
fn ml_onnx_training_run( model: &MlOnnxModel, names: &List<String>, shapes: &List<List<Int>>, datas: &List<List<Float>>, steps: Int, wanted: &String) -> MlOnnxTrainResult
```
