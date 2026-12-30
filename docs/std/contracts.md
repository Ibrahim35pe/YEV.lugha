# `std/contracts.yev`

YEV contracts engine (written in YEV): design-by-contract --
preconditions, postconditions, invariants and ranges, with an
explicit report of what was NOT proven.

Honest scope: a clause is proven only when it was actually
checked and passed. Declaring a clause proves nothing, and an
empty contract is not "proven" either (vacuous truth would hide
exactly the obligations this file exists to surface). Checking
is runtime checking of the conditions supplied; there is no
static prover here and no claim that a checked clause holds
for inputs that were never run. A failed clause is recorded
and reported; nothing aborts the process, so the caller decides
whether a violation is fatal (contract_guard refuses to run
the body when a precondition fails, which is the one place
this layer enforces rather than reports).

## Status

**(3) not yet complete in the documents' full sense** — component `contracts`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/contracts.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/contracts.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/contracts.yev (see docs/std/contracts.md).
// Build and run: yevc run examples/std/contracts.yev
// Expected stdout:
// kind=pre
// blank=true
import "../../std/contracts.yev";

fn main() -> Int {
    var c = contract_new(&"withdraw");
    contract_require(&mut c, &"amount_positive", 50 > 0);
    contract_ensure(&mut c, &"balance_not_negative", 100 - 50 >= 0);
    println("kind=" + contract_kind_name(CONTRACT_PRE));
    println("blank=" + to_string(contract_is_blank(&" ")));
    return 0;
}
```

Output:

```output
kind=pre
blank=true
```

## Types

- `struct ContractClause`
- `struct Contract`
- `struct ContractRange`
- `struct ContractGuardResult`
- `struct ContractOld`
- `struct ContractProof`
- `struct ContractLinClause`
- `struct ContractLinParser`
- `struct ContractLinDef`
- `struct ContractLinExpr`
- `struct ContractLinParsed`
- `struct ContractLinLiteral`
- `struct ContractLinFormula`
- `struct ContractLinFormulaParser`
- `struct ContractLinProveState`

## Constants

`CONTRACT_PRE`, `CONTRACT_POST`, `CONTRACT_INVARIANT`, `CONTRACT_RANGE`, `CONTRACT_PROOF_PROVEN`, `CONTRACT_PROOF_NOT_PROVEN`, `CONTRACT_PROOF_INVALID`

## Functions

108 top-level functions. Methods on the types above are documented by their declarations in `std/contracts.yev` and by `yevc doc std/contracts.yev`.

```text
fn contracts_slice_boundary(data: &String, at: Int) -> Bool
fn contracts_byte_slice(data: &String, start: Int, end: Int) -> String
fn contracts_join_pieces(parts: List<String>) -> String
fn contract_kind_name(kind: Int) -> String
fn contract_copy(s: &String) -> String
fn contract_codepoint_len(s: &String) -> Int
fn contract_is_blank(s: &String) -> Bool
fn contract_new(name: &String) -> Contract
fn contract_clause_index(c: &Contract, name: &String) -> Int
fn contract_kind_valid(kind: Int) -> Bool
fn contract_declare(c: &mut Contract, name: &String, kind: Int) -> Bool
fn contract_record(c: &mut Contract, name: &String, kind: Int, condition: Bool, detail: &String) -> Bool
fn contract_require(c: &mut Contract, name: &String, condition: Bool) -> Bool
fn contract_ensure(c: &mut Contract, name: &String, condition: Bool) -> Bool
fn contract_invariant(c: &mut Contract, name: &String, condition: Bool) -> Bool
fn contract_require_detail(c: &mut Contract, name: &String, condition: Bool, detail: &String) -> Bool
fn contract_require_fn(c: &mut Contract, name: &String, condition: fn() -> Bool) -> Bool
fn contract_invariant_fn(c: &mut Contract, name: &String, condition: fn() -> Bool) -> Bool
fn contract_range_new(lo: Int, hi: Int) -> ContractRange
fn contract_range_contains(r: &ContractRange, value: Int) -> Bool
fn contract_range_width(r: &ContractRange) -> Int
fn contract_range_clamp(r: &ContractRange, value: Int) -> Int
fn contract_require_range(c: &mut Contract, name: &String, value: Int, lo: Int, hi: Int) -> Bool
fn contract_require_range_float(c: &mut Contract, name: &String, value: Float, lo: Float, hi: Float) -> Bool
fn contract_require_nonempty(c: &mut Contract, name: &String, s: &String) -> Bool
fn contract_require_len_between(c: &mut Contract, name: &String, s: &String, lo: Int, hi: Int) -> Bool
fn contract_clause_count(c: &Contract) -> Int
fn contract_passed_count(c: &Contract) -> Int
fn contract_violated_count(c: &Contract) -> Int
fn contract_unproven_count(c: &Contract) -> Int
fn contract_unproven(c: &Contract) -> List<String>
fn contract_violations(c: &Contract) -> List<String>
fn contract_is_proven(c: &Contract) -> Bool
fn contract_reset_clause(c: &mut Contract, name: &String) -> Bool
fn contract_clause_state(c: &Contract, name: &String) -> String
fn contract_report(c: &Contract) -> String
fn contract_guard(c: &mut Contract, pre_name: &String, pre: fn() -> Bool, body: fn() -> Int, post_name: &String, post: fn(Int) -> Bool) -> ContractGuardResult
fn contract_ensure_range(c: &mut Contract, name: &String, value: Int, lo: Int, hi: Int) -> Bool
fn contract_invariant_range(c: &mut Contract, name: &String, value: Int, lo: Int, hi: Int) -> Bool
fn contract_require_positive(c: &mut Contract, name: &String, value: Int) -> Bool
fn contract_require_nonnegative(c: &mut Contract, name: &String, value: Int) -> Bool
fn contract_ensure_eq_int(c: &mut Contract, name: &String, got: Int, want: Int) -> Bool
fn contract_require_all(c: &mut Contract, name: &String, conditions: &List<Bool>) -> Bool
fn contract_require_any(c: &mut Contract, name: &String, conditions: &List<Bool>) -> Bool
fn contract_require_sorted_ints(c: &mut Contract, name: &String, xs: &List<Int>) -> Bool
fn contract_require_unique_strings(c: &mut Contract, name: &String, xs: &List<String>) -> Bool
fn contract_coverage_milli(c: &Contract) -> Int
fn contract_clause_names(c: &Contract, kind: Int) -> List<String>
fn contract_merge(dst: &mut Contract, src: &Contract, prefix: &String) -> Int
fn contract_reset_all(c: &mut Contract) -> Int
fn contract_remove_clause(c: &mut Contract, name: &String) -> Bool
fn contract_summary_line(c: &Contract) -> String
fn contract_old_capture(value: Int) -> ContractOld
fn contract_ensure_unchanged(c: &mut Contract, name: &String, old: &ContractOld, now: Int) -> Bool
fn contract_ensure_increased(c: &mut Contract, name: &String, old: &ContractOld, now: Int) -> Bool
fn contract_ensure_decreased(c: &mut Contract, name: &String, old: &ContractOld, now: Int) -> Bool
fn contract_ensure_frame_ints(c: &mut Contract, name: &String, before: &List<Int>, after: &List<Int>, allowed_index: Int) -> Bool
fn contract_require_one_of_ints(c: &mut Contract, name: &String, value: Int, allowed: &List<Int>) -> Bool
fn contract_require_one_of_strings(c: &mut Contract, name: &String, value: &String, allowed: &List<String>) -> Bool
fn contract_lin_abs(n: Int) -> Int
fn contract_lin_gcd(a: Int, b: Int) -> Int
fn contract_lin_skip(p: &mut ContractLinParser) -> Unit
fn contract_lin_fail(p: &mut ContractLinParser, error: &String) -> Unit
fn contract_lin_var(p: &mut ContractLinParser, name: &String) -> Int
fn contract_lin_add(p: &mut ContractLinParser, at: Int, delta: Int) -> Unit
fn contract_lin_number(p: &mut ContractLinParser) -> Int
fn contract_lin_clone_defs( defs: &List<ContractLinDef>) -> List<ContractLinDef>
fn contract_lin_padded_coeffs(coeffs: &List<Int>, n: Int) -> List<Int>
fn contract_lin_subexpr(p: &mut ContractLinParser) -> ContractLinExpr
fn contract_lin_aux_var(p: &mut ContractLinParser, kind_name: &String) -> Int
fn contract_lin_eq_clauses(p: &ContractLinParser, aux_at: Int, expr: &ContractLinExpr, sign: Int) -> List<ContractLinClause>
fn contract_lin_diff_clause(p: &ContractLinParser, x: &ContractLinExpr, y: &ContractLinExpr) -> ContractLinClause
fn contract_lin_expect(p: &mut ContractLinParser, byte: Int, what: &String) -> Bool
fn contract_lin_minmax_def(p: &mut ContractLinParser, name: &String, a: &ContractLinExpr, b: &ContractLinExpr) -> Int
fn contract_lin_function_term(p: &mut ContractLinParser, name: &String, scale: Int) -> Unit
fn contract_lin_term(p: &mut ContractLinParser, scale: Int) -> Unit
fn contract_lin_expr(p: &mut ContractLinParser, scale: Int) -> Unit
fn contract_lin_parse(text: &String, vars_in: &List<String>) -> ContractLinParsed
fn contract_lin_clone_clause(clause: &ContractLinClause) -> ContractLinClause
fn contract_lin_negated(clause: &ContractLinClause, adjust: Int) -> ContractLinClause
fn contract_lin_padded(clause: &ContractLinClause, nvars: Int) -> ContractLinClause
fn contract_lin_normalise(clause: &ContractLinClause) -> ContractLinClause
fn contract_lin_same(a: &ContractLinClause, b: &ContractLinClause) -> Bool
fn contract_lin_feasible(constraints_in: &List<ContractLinClause>, nvars: Int) -> Int
fn contract_lin_refute(hypotheses: &List<ContractLinClause>, at: Int, fixed: &List<ContractLinClause>, nvars: Int) -> Int
fn contract_lin_refute_defs( defs: &List<ContractLinDef>, at: Int, hypotheses: &List<ContractLinClause>, fixed: &List<ContractLinClause>, nvars: Int) -> Int
fn contract_lin_formula_error( message: &String) -> ContractLinFormula
fn contract_lin_clone_literal( lit: &ContractLinLiteral) -> ContractLinLiteral
fn contract_lin_clone_branch( branch: &List<ContractLinLiteral>) -> List<ContractLinLiteral>
fn contract_lin_clone_branches( branches: &List<List<ContractLinLiteral>>) -> List<List<ContractLinLiteral>>
fn contract_lin_formula_caps( branches: &List<List<ContractLinLiteral>>) -> String
fn contract_lin_formula_or( a: &ContractLinFormula, b: &ContractLinFormula) -> ContractLinFormula
fn contract_lin_formula_and( a: &ContractLinFormula, b: &ContractLinFormula) -> ContractLinFormula
fn contract_lin_formula_not( a: &ContractLinFormula) -> ContractLinFormula
fn contract_lin_formula_skip( p: &mut ContractLinFormulaParser) -> Unit
fn contract_lin_formula_fail( p: &mut ContractLinFormulaParser, message: &String) -> Unit
fn contract_lin_formula_op( p: &mut ContractLinFormulaParser, first: Int, second: Int) -> Bool
fn contract_lin_formula_clause( p: &mut ContractLinFormulaParser) -> ContractLinFormula
fn contract_lin_formula_paren_is_formula( p: &mut ContractLinFormulaParser) -> Bool
fn contract_lin_formula_unary( p: &mut ContractLinFormulaParser) -> ContractLinFormula
fn contract_lin_formula_and_parse( p: &mut ContractLinFormulaParser) -> ContractLinFormula
fn contract_lin_formula_or_parse( p: &mut ContractLinFormulaParser) -> ContractLinFormula
fn contract_lin_formula_impl( p: &mut ContractLinFormulaParser) -> ContractLinFormula
fn contract_lin_parse_formula( text: &String) -> ContractLinFormula
fn contract_lin_literal_clause( clause: &ContractLinClause, negated: Bool) -> ContractLinClause
fn contract_lin_resolve_literal( state: &mut ContractLinProveState, lit: &ContractLinLiteral) -> ContractLinClause
fn contract_prove_linear(hypotheses: &List<String>, goal: &String) -> ContractProof
fn contract_prove_and_record(c: &mut Contract, name: &String, kind: Int, hypotheses: &List<String>, goal: &String) -> ContractProof
```
