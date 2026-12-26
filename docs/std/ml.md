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

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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

## Functions

123 top-level functions. Methods on the types above are documented by their declarations in `std/ml.yev` and by `yevc doc std/ml.yev`.

```text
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
```
