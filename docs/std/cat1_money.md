# `std/cat1_money.yev`

YEV standard library: cat1_money (written in YEV).
Public name: `money` (closure70-b alias; the file
and API keep their historical `cat1_money` names for
compatibility -- import `std/cat1_money.yev`).
Money for commerce / finance / booking / delivery apps.
Amounts are integer minor units (e.g. piasters/cents) so
arithmetic is exact; percentages round half-up on magnitude.
Added by category-sweep group1: no money/cart/loan helpers
existed in std before this unit (see category-sweep/group1).

## Status

**(3) not yet complete in the documents' full sense** — component `money`; audit basis: category-sweep group 1; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat1_money.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat1_money.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat1_money.yev (see docs/std/cat1_money.md).
// Build and run: yevc run examples/std/cat1_money.yev
// Expected stdout:
// price=123.45 EGP
// discount=1500
// split=3334,3334,3333
// vat_part=1400
// schedule_first=3334
import "../../std/cat1_money.yev";
fn main() -> Int {
    println("price=" + cat1_money_format(12345, &"EGP"));
    println("discount=" + to_string(cat1_discount_amount(10000, 20, 1500)));
    let parts = cat1_split(10001, 3);
    println("split=" + to_string(parts[0]) + "," + to_string(parts[1]) + "," + to_string(parts[2]));
    println("vat_part=" + to_string(cat1_vat_part(11400, 14)));
    println("schedule_first=" + to_string(cat1_installment_schedule(10000, 3)[0]));
    return 0;
}
```

Output:

```output
price=123.45 EGP
discount=1500
split=3334,3334,3333
vat_part=1400
schedule_first=3334
```

## Functions

30 top-level functions. Methods on the types above are documented by their declarations in `std/cat1_money.yev` and by `yevc doc std/cat1_money.yev`.

```text
fn cat1_abs_int(x: Int) -> Int
fn cat1_money_format(minor: Int, code: &String) -> String
fn cat1_percent_of(amount: Int, pct: Int) -> Int
fn cat1_discount_amount(amount: Int, pct: Int, cap: Int) -> Int
fn cat1_tax_amount(amount: Int, pct: Int) -> Int
fn cat1_tip_amount(amount: Int, pct: Int) -> Int
fn cat1_split(amount: Int, people: Int) -> List<Int>
fn cat1_change(paid: Int, due: Int) -> Option<Int>
fn cat1_cart_line(unit_minor: Int, qty: Int) -> Int
fn cat1_shipping_fee(subtotal: Int, free_threshold: Int, fee: Int) -> Int
fn cat1_pow_float(base: Float, exp: Int) -> Float
fn cat1_round_float_to_int(x: Float) -> Int
fn cat1_loan_payment(principal_minor: Int, annual_rate_pct: Float, months: Int) -> Int
fn cat1_loan_total_interest(principal_minor: Int, annual_rate_pct: Float, months: Int) -> Int
fn cat1_compound(principal_minor: Int, annual_rate_pct: Float, years: Int, per_year: Int) -> Int
fn cat1_simple_interest(principal_minor: Int, annual_rate_pct: Float, years: Int) -> Int
fn cat1_budget_used_pct(spent: Int, budget: Int) -> Int
fn cat1_fx_convert(amount_minor: Int, rate_num: Int, rate_den: Int) -> Int
fn cat1_vat_extract_net(gross_minor: Int, pct: Int) -> Int
fn cat1_vat_part(gross_minor: Int, pct: Int) -> Int
fn cat1_bulk_unit_price(unit_minor: Int, qty: Int, tier_qty: Int, tier_pct: Int) -> Int
fn cat1_loyalty_points(amount_minor: Int, minor_per_point: Int) -> Int
fn cat1_prorate(amount_minor: Int, used_days: Int, period_days: Int) -> Int
fn cat1_installment_schedule(total_minor: Int, months: Int) -> List<Int>
fn cat1_amortization_balances(principal_minor: Int, annual_rate_pct: Float, months: Int) -> List<Int>
fn cat1_reorder_point(daily_sales: Int, lead_days: Int, safety_stock: Int) -> Int
fn cat1_sqrt_float(x: Float) -> Float
fn cat1_eoq(annual_demand: Int, order_cost_minor: Int, holding_cost_minor: Int) -> Int
fn cat1_late_fee(amount_minor: Int, days_overdue: Int, monthly_pct: Int) -> Int
fn cat1_cash_round(amount_minor: Int, step_minor: Int) -> Int
```
