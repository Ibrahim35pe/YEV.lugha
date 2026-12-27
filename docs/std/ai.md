# `std/ai.yev`

YEV AI engine (written in YEV, on top of std/ml and std/hash):
explicit local/remote placement, declared data transfer,
memory/thermal/energy budgets that degrade or stop a run, and
model verification by fingerprint, version and size.

Honest scope: this layer decides WHERE a run may happen and
whether it may happen at all, and it runs the small local
models from std/ml. It contains no network client and no
large-model runtime: a "remote" decision is a verdict for a
platform adapter to act on, never a silent upload performed
here. Placement is explicit by construction -- local means
local, and the only way a run leaves the device is a policy
that says so plus a data declaration naming what leaves, to
where, why and for how long. Budgets are evaluated from
conditions the adapter reports; this layer cannot read real
temperature or battery sensors itself.

## Status

**(3) not yet complete in the documents' full sense** — component `ai`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/ai.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/ai.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/ai.yev (see docs/std/ai.md).
// Build and run: yevc run examples/std/ai.yev
// Expected stdout:
// version=1.2.3
// at_least=true
// blank=true
// joined=local-first
import "../../std/ai.yev";

fn main() -> Int {
    let v = ai_parse_version(&"1.2.3");
    println("version=" + ai_version_string(&v));
    println("at_least=" + to_string(ai_version_at_least(&v, &ai_version_new(1, 0, 0))));
    println("blank=" + to_string(ai_is_blank(&"  ")));
    println("joined=" + ai_join(&["local", "first"], &"-"));
    return 0;
}
```

Output:

```output
version=1.2.3
at_least=true
blank=true
joined=local-first
```

## Types

- `struct AiVersion`
- `struct AiModel`
- `struct AiVerifyResult`
- `struct AiDataDeclaration`
- `struct AiPolicy`
- `struct AiBudget`
- `struct AiConditions`
- `struct AiBudgetVerdict`
- `struct AiDegradePlan`
- `struct AiSession`
- `struct AiRunDecision`
- `struct AiPrediction`

## Constants

`AI_LOCAL`, `AI_REMOTE`, `AI_LOCAL_FIRST`, `AI_BUDGET_OK`, `AI_BUDGET_DEGRADED`, `AI_BUDGET_STOPPED`, `AI_REASON_NONE`, `AI_REASON_UNVERIFIED_MODEL`, `AI_REASON_UNDECLARED_TRANSFER`, `AI_REASON_BUDGET_STOPPED`, `AI_REASON_INPUT_TOO_LARGE`, `AI_REASON_WRONG_PLACEMENT`, `AI_REASON_BAD_POLICY`, `AI_REASON_BAD_MODEL`, `AI_VERIFY_OK`, `AI_VERIFY_SIZE_MISMATCH`, `AI_VERIFY_FINGERPRINT_MISMATCH`, `AI_VERIFY_VERSION_TOO_OLD`, `AI_VERIFY_BAD_DESCRIPTOR`

## Functions

41 top-level functions. Methods on the types above are documented by their declarations in `std/ai.yev` and by `yevc doc std/ai.yev`.

```text
fn ai_reason_name(code: Int) -> String
fn ai_placement_name(placement: Int) -> String
fn ai_copy(s: &String) -> String
fn ai_is_blank(s: &String) -> Bool
fn ai_list_contains(xs: &List<String>, v: &String) -> Bool
fn ai_join(xs: &List<String>, sep: &String) -> String
fn ai_version_new(major: Int, minor: Int, patch: Int) -> AiVersion
fn ai_parse_version(s: &String) -> AiVersion
fn ai_version_compare(a: &AiVersion, b: &AiVersion) -> Int
fn ai_version_at_least(v: &AiVersion, minimum: &AiVersion) -> Bool
fn ai_version_string(v: &AiVersion) -> String
fn ai_is_hex64(s: &String) -> Bool
fn ai_fingerprint(content: &String) -> String
fn ai_model_new(name: &String, version: AiVersion, size_bytes: Int, fingerprint_hex: &String, input_dims: Int) -> AiModel
fn ai_verify_model(model: &AiModel, content: &String, minimum: &AiVersion) -> AiVerifyResult
fn ai_no_declaration() -> AiDataDeclaration
fn ai_declare_data(categories: &List<String>, purpose: &String, destination: &String, retention_days: Int) -> AiDataDeclaration
fn ai_declaration_valid(decl: &AiDataDeclaration) -> Bool
fn ai_policy_new(placement: Int, allow_remote_fallback: Bool, max_input_chars: Int) -> AiPolicy
fn ai_transfer_disclosure(policy: &AiPolicy, decl: &AiDataDeclaration) -> String
fn ai_budget_new(max_memory_mb: Int, max_temp_milli_c: Int, max_energy_mwh: Int, warn_percent: Int) -> AiBudget
fn ai_conditions(memory_used_mb: Int, temp_milli_c: Int, energy_used_mwh: Int, battery_percent: Int, charging: Bool) -> AiConditions
fn ai_share_milli(used: Int, limit: Int) -> Int
fn ai_budget_evaluate(budget: &AiBudget, cond: &AiConditions) -> AiBudgetVerdict
fn ai_degrade_plan(verdict: &AiBudgetVerdict, policy: &AiPolicy) -> AiDegradePlan
fn ai_memory_fits(model: &AiModel, budget: &AiBudget) -> Bool
fn ai_session_new(policy: AiPolicy, model: AiModel, declaration: AiDataDeclaration, budget: AiBudget) -> AiSession
fn ai_session_verify(session: &mut AiSession, content: &String, minimum: &AiVersion) -> AiVerifyResult
fn ai_blocked(session: &mut AiSession, reason: Int) -> AiRunDecision
fn ai_can_run(session: &mut AiSession, cond: &AiConditions, input_chars: Int) -> AiRunDecision
fn ai_prediction_blocked(reason: Int) -> AiPrediction
fn ai_local_linear_predict(session: &mut AiSession, model: &MlLinearModel, x: Float, cond: &AiConditions) -> AiPrediction
fn ai_local_logistic_classify(session: &mut AiSession, model: &MlLogisticModel, features: &List<Float>, cond: &AiConditions) -> AiPrediction
fn ai_estimate_tokens(text: &String) -> Int
fn ai_estimate_cost_milli(text: &String, price_milli_per_1k: Int) -> Int
fn ai_audit_count(session: &AiSession) -> Int
fn ai_audit_entry(session: &AiSession, index: Int) -> String
fn ai_cosine_milli(a: &List<Float>, b: &List<Float>) -> Int
fn ai_topk_indices(scores: &List<Float>, k: Int) -> List<Int>
fn ai_chunk_text(text: &String, max_chars: Int) -> List<String>
fn ai_softmax_milli(logits: &List<Float>) -> List<Int>
```
